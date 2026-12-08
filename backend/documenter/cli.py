"""Unified CLI for kernelMap C/Linux Struct Documenter."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import uvicorn

from .api import create_app
from .db import Database

# Duplicated locally so `serve` does not import clang-dependent indexer modules.
DEFAULT_EXCLUDES = ("drivers/", "sound/", "samples/", "tools/", "Documentation/")


def _split_csv(val: str | None) -> tuple[str, ...]:
    if not val:
        return ()
    return tuple(x.strip() for x in val.split(",") if x.strip())


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="documenter",
        description="kernelMap: C & Linux kernel struct documenter, verifier, and explorer.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # index
    p_idx = sub.add_parser("index", help="Index compile_commands.json into SQLite")
    p_idx.add_argument("--compile-commands", required=True)
    p_idx.add_argument("--repo-root", required=True)
    p_idx.add_argument("--db", required=True)
    p_idx.add_argument("--overlay", default=None)
    p_idx.add_argument("--include", default="")
    p_idx.add_argument(
        "--exclude",
        default=",".join(DEFAULT_EXCLUDES),
    )
    p_idx.add_argument("--jobs", type=int, default=None)
    p_idx.add_argument("--repo-name", default=None)
    p_idx.add_argument("--max-tus", type=int, default=None)
    p_idx.add_argument(
        "--include-c-structs",
        action="store_true",
        help="Include file-local structs defined in .c files (default: headers only)",
    )
    p_idx.add_argument(
        "--no-resolve-bodies",
        action="store_true",
        help="Skip Pass 2 .c lookup for header-declared functions",
    )

    # verify
    p_ver = sub.add_parser("verify", help="Verify indexed SQLite DB against DWARF/BTF/source")
    p_ver.add_argument("--db", required=True)
    p_ver.add_argument("--repo-root", required=True)
    p_ver.add_argument("--obj-dir", action="append", default=[])
    p_ver.add_argument("--btf", default=None)
    p_ver.add_argument("--roundtrip-limit", type=int, default=3000)

    # serve
    p_srv = sub.add_parser("serve", help="Start FastAPI server (+ built frontend if present)")
    p_srv.add_argument("--db", required=True)
    p_srv.add_argument("--overlay", default="overlays/linux-core.yaml")
    p_srv.add_argument("--frontend-dist", default="frontend/dist")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8000)
    p_srv.add_argument(
        "--read-only",
        action=argparse.BooleanOptionalAction,
        default=_env_flag("KERNELMAP_READ_ONLY"),
        help="Disable POST /api/v1/overlays mutations (or set KERNELMAP_READ_ONLY=1)",
    )

    # stats
    p_st = sub.add_parser("stats", help="Print snapshot statistics")
    p_st.add_argument("--db", required=True)

    # enrich-syscalls
    p_sc = sub.add_parser(
        "enrich-syscalls",
        help="Extract SYSCALL_DEFINE* entries & apply overlays to an existing snapshot DB",
    )
    p_sc.add_argument("--db", required=True)
    p_sc.add_argument("--repo-root", required=True)
    p_sc.add_argument("--overlay", default=None)

    args = parser.parse_args()

    if args.command == "index":
        from .indexer import index_compile_commands

        res = index_compile_commands(
            compile_commands_path=args.compile_commands,
            repo_root=args.repo_root,
            db_path=args.db,
            overlay_path=args.overlay,
            include_prefixes=_split_csv(args.include),
            exclude_prefixes=_split_csv(args.exclude),
            jobs=args.jobs,
            repo_name=args.repo_name,
            max_tus=args.max_tus,
            header_structs_only=not args.include_c_structs,
            resolve_missing_bodies=not args.no_resolve_bodies,
        )
        print(json.dumps(res, indent=2))
    elif args.command == "verify":
        from .verifier import verify_snapshot

        res = verify_snapshot(
            db_path=args.db,
            repo_root=args.repo_root,
            obj_dirs=args.obj_dir,
            btf_path=args.btf,
            roundtrip_limit=args.roundtrip_limit,
        )
        print(json.dumps(res, indent=2))
    elif args.command == "serve":
        dist = Path(args.frontend_dist) if args.frontend_dist else None
        app = create_app(
            db_path=args.db,
            overlay_path=args.overlay,
            frontend_dist=dist if dist and dist.is_dir() else None,
            read_only=bool(args.read_only),
        )
        uvicorn.run(app, host=args.host, port=args.port)
    elif args.command == "stats":
        with Database(args.db) as db:
            print(json.dumps(db.get_stats(), indent=2))
    elif args.command == "enrich-syscalls":
        from .syscalls import extract_syscalls_into_db

        with Database(args.db) as db:
            db.init_schema()
            ov_res = (
                db.apply_overlay_file(args.overlay)
                if args.overlay
                else {"edges_applied": 0, "notes_applied": 0, "skipped": 0}
            )
            sc_res = extract_syscalls_into_db(
                db, args.repo_root, overlay_path=args.overlay
            )
            print(json.dumps({"overlay": ov_res, "syscalls": sc_res}, indent=2))


if __name__ == "__main__":
    main()
