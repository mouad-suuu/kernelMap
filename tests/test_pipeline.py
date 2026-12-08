"""End-to-end integration tests for indexing, overlays, DWARF verification, and API."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from documenter.api import create_app
from documenter.db import Database
from documenter.indexer import index_compile_commands
from documenter.verifier import verify_snapshot

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "mini_kernel"
REPO_ROOT_OVERLAY = Path(__file__).resolve().parents[1] / "overlays" / "linux-core.yaml"


@pytest.fixture()
def indexed_workspace(tmp_path: Path):
    src_root = tmp_path / "mini_kernel"
    shutil.copytree(FIXTURE_DIR, src_root)
    obj_dir = tmp_path / "objs"
    obj_dir.mkdir(parents=True)

    c_files = [
        src_root / "mm" / "memory.c",
        src_root / "fs" / "inode.c",
        src_root / "drivers" / "dummy.c",
    ]
    cc_entries = []
    for cf in c_files:
        obj_file = obj_dir / f"{cf.stem}.o"
        cmd = [
            "clang",
            "-g",
            "-O0",
            "-std=gnu11",
            f"-I{src_root / 'include'}",
            "-c",
            str(cf),
            "-o",
            str(obj_file),
        ]
        subprocess.check_call(cmd, cwd=src_root)
        cc_entries.append(
            {
                "directory": str(src_root),
                "file": str(cf),
                "arguments": cmd,
            }
        )

    cc_path = src_root / "compile_commands.json"
    cc_path.write_text(json.dumps(cc_entries, indent=2), encoding="utf-8")

    overlay_copy = tmp_path / "overlay.yaml"
    shutil.copy(REPO_ROOT_OVERLAY, overlay_copy)

    db_path = tmp_path / "test.db"
    idx_res = index_compile_commands(
        compile_commands_path=cc_path,
        repo_root=src_root,
        db_path=db_path,
        overlay_path=overlay_copy,
        include_prefixes=("mm/", "fs/"),
        exclude_prefixes=("drivers/",),
        jobs=2,
        repo_name="mini_kernel",
    )

    ver_res = verify_snapshot(
        db_path=db_path,
        repo_root=src_root,
        obj_dirs=[obj_dir],
    )

    return {
        "src_root": src_root,
        "obj_dir": obj_dir,
        "db_path": db_path,
        "overlay_path": overlay_copy,
        "idx_res": idx_res,
        "ver_res": ver_res,
    }


def test_indexer_exclusion_and_extraction(indexed_workspace):
    db = Database(indexed_workspace["db_path"])
    try:
        # Driver struct must be excluded
        assert db.resolve_seed_struct("ignored_driver_struct") is None

        # Core structs present with source, comments, and fields including nested anonymous union
        mm = db.resolve_seed_struct("mm_struct")
        assert mm is not None
        assert mm["defining_file"] == "include/mm.h"
        assert "virtual address space descriptor" in mm["raw_comment"]
        assert "struct mm_struct" in mm["source_code"]
        assert mm["size_bytes"] and mm["size_bytes"] > 0

        detail = db.get_struct_detail(mm["id"])
        assert detail is not None
        field_names = {f["name"]: f for f in detail["fields"]}
        assert "mmap" in field_names
        assert "mm_users" in field_names
        assert "exe_file" in field_names  # nested inside anonymous union!
        assert field_names["exe_file"]["target_struct_name"] == "file"
        assert field_names["exe_file"]["edge_kind"] == "pointer"
        assert field_names["exe_file"]["offset_bits"] is not None

        # Multi-label function role classification
        roles = detail["functions_by_role"]
        returns_names = {f["name"] for f in roles["returns"]}
        inits_names = {f["name"] for f in roles["initializes"]}
        takes_map = {f["name"]: f for f in roles["takes"]}
        destroys_names = {f["name"] for f in roles["destroys"]}

        assert "mm_alloc" in returns_names
        assert "mm_alloc" in inits_names  # collides cleanly: returns + initializes
        assert "mm_init" in inits_names
        assert "mm_init" in takes_map
        assert "inspect_mm" in takes_map
        assert takes_map["inspect_mm"]["is_const"] == 1
        assert takes_map["mm_init"]["is_const"] == 0
        assert "mmput" in destroys_names
        assert "mmget" in takes_map
        assert takes_map["mmget"]["is_static_inline"] == 1

        # out_param on create_vma for vm_area_struct
        vma = db.resolve_seed_struct("vm_area_struct")
        assert vma is not None
        vma_detail = db.get_struct_detail(vma["id"])
        assert "create_vma" in {f["name"] for f in vma_detail["functions_by_role"]["out_param"]}

        # Function detail contains exact source & comment
        mm_alloc_id = next(f["id"] for f in roles["returns"] if f["name"] == "mm_alloc")
        fn_detail = db.get_function_detail(mm_alloc_id)
        assert fn_detail is not None
        assert "calloc" in fn_detail["function"]["source_code"]
        assert fn_detail["function"]["def_file"] == "mm/memory.c"
        assert fn_detail["function"]["decl_file"] == "include/mm.h"
        assert fn_detail["function"]["visibility"] == "public_api"

        # Pass 2 source_resolver resolved mm_dup_external from uncompiled kernel/fork_sim.c
        dup_item = next(f for f in roles["returns"] if f["name"] == "mm_dup_external")
        assert dup_item["visibility"] == "public_api"
        assert dup_item["source_origin"] == "source_lookup"
        assert dup_item["is_core_header"] is True
        dup_detail = db.get_function_detail(dup_item["id"])
        assert dup_detail is not None
        assert dup_detail["function"]["def_file"] == "kernel/fork_sim.c"
        assert "clone a memory descriptor" in dup_detail["function"]["def_comment"]
        assert "oldmm->total_vm" in dup_detail["function"]["source_code"]
    finally:
        db.close()


def test_dwarf_and_roundtrip_verification(indexed_workspace):
    ver = indexed_workspace["ver_res"]
    assert ver["dwarf"]["mismatch"] == 0
    assert ver["dwarf"]["pass"] >= 7  # includes typedef'd atomic_t and spinlock_t!
    assert ver["roundtrip"]["mismatch"] == 0
    assert ver["roundtrip"]["pass"] > 0

    db = Database(indexed_workspace["db_path"])
    try:
        mm = db.resolve_seed_struct("mm_struct")
        assert mm["verification_status"] == "verified"

        atomic_st = db.resolve_seed_struct("atomic_t")
        assert atomic_st is not None
        assert atomic_st["verification_status"] == "verified"

        # Default hide_plumbing=True keeps atomic_t & spinlock_t off the canvas
        sub_clean = db.get_subgraph("mm_struct", depth=2, hide_plumbing=True)
        assert sub_clean is not None
        clean_names = {n["name"] for n in sub_clean["nodes"]}
        assert "atomic_t" not in clean_names
        assert "spinlock_t" not in clean_names
        assert "list_head" in clean_names

        # With hide_plumbing=False, boundary stop-list still marks atomic_t as boundary
        sub = db.get_subgraph("mm_struct", depth=2, hide_plumbing=False)
        assert sub is not None
        assert any(
            e["source"] == "manual"
            and e["kind"] == "list_head"
            and e["from_field_name"] == "mmlist"
            for e in sub["edges"]
        )
        by_name = {n["name"]: n for n in sub["nodes"]}
        assert by_name["list_head"]["is_boundary"] is True
        assert by_name["atomic_t"]["is_boundary"] is True
    finally:
        db.close()


def test_fastapi_endpoints_and_live_overlay(indexed_workspace):
    app = create_app(
        db_path=indexed_workspace["db_path"],
        overlay_path=indexed_workspace["overlay_path"],
    )
    client = TestClient(app)

    meta_resp = client.get("/api/v1/meta")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    assert meta["counts"]["structs"] >= 6
    assert meta["verification"]["structs"]["verified"] >= 5

    search_resp = client.get("/api/v1/search?q=mm_alloc")
    assert search_resp.status_code == 200
    assert any(f["name"] == "mm_alloc" for f in search_resp.json()["functions"])

    graph_resp = client.get("/api/v1/graph?seed=mm_struct&depth=2")
    assert graph_resp.status_code == 200
    graph = graph_resp.json()
    assert graph["seed"] == "mm_struct"
    mm_node = next(n for n in graph["nodes"] if n["name"] == "mm_struct")

    struct_resp = client.get(f"/api/v1/structs/{mm_node['id']}")
    assert struct_resp.status_code == 200
    struct_payload = struct_resp.json()
    assert struct_payload["struct"]["name"] == "mm_struct"
    assert any(sc["name"] == "brk" for sc in struct_payload["syscalls"])

    brk_item = next(sc for sc in struct_payload["syscalls"] if sc["name"] == "brk")
    sc_detail_resp = client.get(f"/api/v1/syscalls/{brk_item['id']}")
    assert sc_detail_resp.status_code == 200
    sc_detail = sc_detail_resp.json()
    assert "SYSCALL_DEFINE1(brk" in sc_detail["syscall"]["source_code"]
    assert any(ls["struct_name"] == "mm_struct" for ls in sc_detail["linked_structs"])

    # Also verify openat linked to file
    file_graph0 = client.get("/api/v1/graph?seed=file&depth=0").json()
    file_id = file_graph0["seed_id"]
    file_detail = client.get(f"/api/v1/structs/{file_id}").json()
    assert any(sc["name"] == "openat" for sc in file_detail["syscalls"])

    # Add a new manual overlay link via API and verify persistence in YAML & graph
    ov_resp = client.post(
        "/api/v1/overlays",
        json={
            "from_struct": "file",
            "from_field": "f_list",
            "to_struct": "file",
            "kind": "list_head",
            "label": "open files list",
            "confidence": "verified",
        },
    )
    assert ov_resp.status_code == 200
    assert "open files list" in indexed_workspace["overlay_path"].read_text(encoding="utf-8")

    file_graph = client.get("/api/v1/graph?seed=file&depth=1").json()
    assert any(e["label"] == "open files list" for e in file_graph["edges"])

    # Multi-seed curated query + hide_plumbing=true
    multi_graph = client.get(
        "/api/v1/graph?seed=file,dentry,inode&depth=0&hide_plumbing=true"
    ).json()
    assert len(multi_graph["seed_ids"]) == 3
    multi_names = {n["name"] for n in multi_graph["nodes"]}
    assert {"file", "dentry", "inode"} == multi_names
    assert all(n["is_seed"] for n in multi_graph["nodes"])


def test_read_only_mode_and_static_root_assets(indexed_workspace, tmp_path: Path):
    import importlib.util
    import os
    import shutil

    dist_dir = tmp_path / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html>kernelMap</html>", encoding="utf-8")
    (dist_dir / "favicon.png").write_bytes(b"PNGFAV")
    (dist_dir / "logo.png").write_bytes(b"PNGLOGO")

    # Copy DB into a strictly read-only directory (simulating Vercel /var/task or Docker :ro)
    ro_dir = tmp_path / "ro_mount"
    ro_dir.mkdir()
    ro_db = ro_dir / "readonly.db"
    shutil.copy2(indexed_workspace["db_path"], ro_db)
    ro_db.chmod(0o444)
    ro_dir.chmod(0o555)

    try:
        ro_app = create_app(
            db_path=ro_db,
            overlay_path=indexed_workspace["overlay_path"],
            frontend_dist=dist_dir,
            read_only=True,
        )
        client = TestClient(ro_app)

        meta = client.get("/api/v1/meta").json()
        assert meta["read_only"] is True
        assert meta["counts"]["structs"] >= 6

        post_res = client.post(
            "/api/v1/overlays",
            json={"struct_name": "file", "note": "should fail in read-only"},
        )
        assert post_res.status_code == 403

        assert client.get("/").status_code == 200
        fav_res = client.get("/favicon.png")
        assert fav_res.status_code == 200
        assert fav_res.content == b"PNGFAV"

        logo_res = client.get("/logo.png")
        assert logo_res.status_code == 200
        assert logo_res.content == b"PNGLOGO"

        assert client.get("/does-not-exist.png").status_code == 404

        # Verify Vercel ASGI entrypoint api/index.py loads and serves read-only cleanly
        prev_env = os.environ.get("KERNELMAP_DB")
        os.environ["KERNELMAP_DB"] = str(ro_db)
        try:
            api_entry = Path(__file__).resolve().parent.parent / "api" / "index.py"
            spec = importlib.util.spec_from_file_location("vercel_api_index", api_entry)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            vercel_client = TestClient(mod.app)
            v_meta = vercel_client.get("/api/v1/meta")
            assert v_meta.status_code == 200
            assert v_meta.json()["read_only"] is True
            assert vercel_client.post(
                "/api/v1/overlays",
                json={"struct_name": "file", "note": "blocked"},
            ).status_code == 403
        finally:
            if prev_env is None:
                os.environ.pop("KERNELMAP_DB", None)
            else:
                os.environ["KERNELMAP_DB"] = prev_env
    finally:
        ro_dir.chmod(0o755)
        ro_db.chmod(0o644)


def test_cli_end_to_end(indexed_workspace, tmp_path: Path):
    import sys

    cli_db = tmp_path / "cli.db"
    cc_path = indexed_workspace["src_root"] / "compile_commands.json"

    idx_out = subprocess.check_output(
        [
            sys.executable,
            "-m",
            "documenter.cli",
            "index",
            "--compile-commands",
            str(cc_path),
            "--repo-root",
            str(indexed_workspace["src_root"]),
            "--db",
            str(cli_db),
            "--overlay",
            str(indexed_workspace["overlay_path"]),
            "--include",
            "mm/,fs/",
            "--exclude",
            "drivers/",
        ],
        text=True,
    )
    assert '"structs"' in idx_out

    ver_out = subprocess.check_output(
        [
            sys.executable,
            "-m",
            "documenter.cli",
            "verify",
            "--db",
            str(cli_db),
            "--repo-root",
            str(indexed_workspace["src_root"]),
            "--obj-dir",
            str(indexed_workspace["obj_dir"]),
        ],
        text=True,
    )
    ver_json = json.loads(ver_out)
    assert ver_json["dwarf"]["mismatch"] == 0
    assert ver_json["roundtrip"]["mismatch"] == 0

    stats_out = subprocess.check_output(
        [sys.executable, "-m", "documenter.cli", "stats", "--db", str(cli_db)],
        text=True,
    )
    stats_json = json.loads(stats_out)
    assert stats_json["counts"]["structs"] >= 6
    assert len(stats_json["top_structs"]) > 0

