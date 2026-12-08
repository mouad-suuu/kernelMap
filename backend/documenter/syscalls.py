"""Linux SYSCALL_DEFINE extraction and struct-linkage pass."""

from __future__ import annotations

import bisect
import re
from pathlib import Path
from typing import Any

import yaml

from .db import PLUMBING_STRUCTS, Database
from .source_resolver import (
    _IDENT_CALL_RE,
    _extract_preceding_comment,
    _find_matching_brace,
    _find_matching_paren,
    _mask_c_text,
)

_SYSCALL_DEF_RE = re.compile(r"^SYSCALL_DEFINE([0-6])\s*\(", re.MULTILINE)
_STRUCT_MENTION_RE = re.compile(r"\bstruct\s+([A-Za-z_][A-Za-z0-9_]*)\b")

_CALL_NOISE = {
    "if",
    "for",
    "while",
    "switch",
    "return",
    "sizeof",
    "typeof",
    "likely",
    "unlikely",
    "IS_ERR",
    "PTR_ERR",
    "ERR_PTR",
    "IS_ERR_OR_NULL",
    "put_user",
    "get_user",
    "copy_from_user",
    "copy_to_user",
    "BUG_ON",
    "WARN_ON",
    "WARN_ON_ONCE",
}

_SYSCALL_SUBDIRS = ("mm", "fs", "kernel", "ipc", "net", "security", "block", "io_uring")


def _split_macro_args(raw_args: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    for ch in raw_args:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(" ".join("".join(cur).split()))
            cur = []
            continue
        cur.append(ch)
    tail = " ".join("".join(cur).split())
    if tail:
        parts.append(tail)
    return parts


def _build_syscall_signature(name: str, arity: int, raw_args: str) -> str:
    if arity == 0:
        return f"long sys_{name}(void)"
    parts = _split_macro_args(raw_args)
    if len(parts) < 3:
        return f"long sys_{name}(...)"
    params: list[str] = []
    # args[0] is syscall name, followed by (type_i, arg_i) pairs
    pair_tokens = parts[1:]
    for i in range(0, len(pair_tokens) - 1, 2):
        t = pair_tokens[i]
        a = pair_tokens[i + 1]
        if t.endswith("*"):
            params.append(f"{t}{a}")
        else:
            params.append(f"{t} {a}")
    return f"long sys_{name}({', '.join(params) or 'void'})"


def _collect_syscall_files(repo_root: Path) -> list[Path]:
    root = repo_root.resolve()
    is_linux = (root / "mm").is_dir() and (root / "kernel").is_dir()
    dirs = (
        [root / d for d in _SYSCALL_SUBDIRS if (root / d).is_dir()]
        if is_linux
        else [root]
    )

    files: list[tuple[int, str, Path]] = []
    seen: set[Path] = set()
    for base in dirs:
        for p in base.rglob("*.c"):
            if p in seen:
                continue
            name = p.name
            if name.endswith(".mod.c") or name == "nommu.c" or "compat" in name:
                continue
            try:
                rel = p.resolve().relative_to(root).as_posix()
            except Exception:
                continue
            if any(
                rel.startswith(ex)
                for ex in ("drivers/", "sound/", "samples/", "tools/", "Documentation/", ".git/")
            ):
                continue
            seen.add(p)
            files.append((rel.count("/"), rel, p))

    # Prefer top-level mm/, fs/, kernel/ over nested arch/fs drivers
    files.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in files]


def _preload_canonical_structs(db: Database, snapshot_id: int) -> dict[str, int]:
    rows = db.conn.execute(
        """
        SELECT s.id, s.name, s.defining_file, s.size_bytes, s.verification_status,
               (SELECT COUNT(*) FROM fields f WHERE f.struct_id = s.id) AS field_count
        FROM structs s
        WHERE s.snapshot_id = ? AND s.is_anonymous = 0
        ORDER BY
            CASE WHEN s.size_bytes IS NOT NULL THEN 0 ELSE 1 END,
            field_count DESC,
            CASE
                WHEN s.defining_file LIKE 'include/linux/%' THEN 0
                WHEN s.defining_file LIKE 'include/%' THEN 1
                ELSE 2
            END,
            CASE s.verification_status WHEN 'verified' THEN 0 ELSE 1 END,
            s.id ASC
        """,
        (snapshot_id,),
    ).fetchall()
    by_name: dict[str, int] = {}
    for r in rows:
        if r["name"] not in by_name:
            by_name[r["name"]] = int(r["id"])
    return by_name


def _preload_fn_struct_map(
    db: Database, snapshot_id: int, plumbing_set: set[str]
) -> dict[str, list[tuple[int, str, str]]]:
    rows = db.conn.execute(
        """
        SELECT fn.name AS fn_name, s.id AS struct_id, s.name AS struct_name, l.role
        FROM function_struct_links l
        JOIN functions fn ON fn.id = l.function_id
        JOIN structs s ON s.id = l.struct_id
        WHERE fn.snapshot_id = ?
          AND s.is_anonymous = 0
          AND l.role IN ('returns', 'initializes', 'takes', 'out_param')
        ORDER BY
            CASE l.role
                WHEN 'returns' THEN 0
                WHEN 'initializes' THEN 1
                WHEN 'out_param' THEN 2
                ELSE 3
            END,
            CASE l.confidence
                WHEN 'verified' THEN 0
                WHEN 'exact' THEN 1
                ELSE 2
            END
        """,
        (snapshot_id,),
    ).fetchall()
    mapping: dict[str, list[tuple[int, str, str]]] = {}
    for r in rows:
        sname = r["struct_name"]
        if sname in plumbing_set:
            continue
        lst = mapping.setdefault(r["fn_name"], [])
        if all(item[0] != int(r["struct_id"]) for item in lst):
            lst.append((int(r["struct_id"]), sname, r["role"]))
    return mapping


def _collect_body_links(
    masked_body: str,
    struct_id_by_name: dict[str, int],
    fn_struct_map: dict[str, list[tuple[int, str, str]]],
    plumbing_set: set[str],
) -> dict[int, tuple[str, str, str]]:
    """Return {struct_id: (reason, source, confidence)}."""
    links: dict[int, tuple[str, str, str]] = {}

    def _add(sname: str, reason: str, source: str, conf: str) -> None:
        sid = struct_id_by_name.get(sname)
        if sid is None:
            return
        prev = links.get(sid)
        if prev is None or (prev[1] == "call_graph" and source != "call_graph"):
            links[sid] = (reason, source, conf)

    # 1. Explicit struct references
    for m in _STRUCT_MENTION_RE.finditer(masked_body):
        sname = m.group(1)
        if sname not in plumbing_set:
            _add(sname, f"struct {sname} in syscall body", "body_ref", "exact")

    # 2. Core kernel task/VFS/MM idioms
    if "current->mm" in masked_body or "mmput(" in masked_body or "get_task_mm(" in masked_body:
        _add("mm_struct", "accesses current->mm", "body_ref", "exact")
    if (
        "current->files" in masked_body
        or re.search(r"\b(?:fdget(?:_pos|_raw)?|class_fd|fget|close_fd)\s*\(", masked_body)
    ):
        _add("file", "resolves file descriptor to struct file", "body_ref", "exact")
        _add("files_struct", "operates on process fd table", "body_ref", "exact")
    if "current->fs" in masked_body:
        _add("fs_struct", "reads/updates process root & cwd", "body_ref", "exact")
    if "current->nsproxy" in masked_body or "nsproxy" in masked_body:
        _add("nsproxy", "accesses task namespace proxy", "body_ref", "exact")
    if "current->cred" in masked_body or "current_cred(" in masked_body:
        _add("cred", "checks process credentials", "body_ref", "exact")
    if "current->sighand" in masked_body:
        _add("sighand_struct", "accesses task signal handler table", "body_ref", "exact")
    if re.search(r"\b(?:sockfd_lookup|sockfd_put|sock_alloc|__sys_socket)\b", masked_body):
        _add("socket", "operates on kernel struct socket", "body_ref", "exact")
        _add("sock", "operates on underlying transport struct sock", "body_ref", "exact")
    if re.search(r"\b(?:lookup_user_key|key_put|key_alloc)\b", masked_body):
        _add("key", "operates on kernel keyring object", "body_ref", "exact")
    if re.search(r"\b(?:find_vma|vma_lookup|mas_find|vma_iter_)\b", masked_body):
        _add("vm_area_struct", "walks/modifies VMAs", "body_ref", "exact")

    # 3. 1-hop call-graph links via called kernel helpers
    call_hits: list[tuple[int, str, str]] = []
    for fn_name in _IDENT_CALL_RE.findall(masked_body):
        if fn_name in _CALL_NOISE:
            continue
        for sid, _sname, role in fn_struct_map.get(fn_name, ()):
            if sid not in links and all(item[0] != sid for item in call_hits):
                call_hits.append((sid, f"calls {fn_name}() ({role})", fn_name))
            if len(call_hits) >= 6:
                break
        if len(call_hits) >= 6:
            break

    for sid, reason, _ in call_hits:
        links[sid] = (reason, "call_graph", "heuristic")

    return links


def extract_syscalls_into_db(
    db: Database,
    repo_root: str | Path,
    overlay_path: str | Path | None = None,
    snapshot_id: int | None = None,
) -> dict[str, int]:
    """Scan SYSCALL_DEFINE* definitions and populate syscalls + syscall_struct_links."""
    db.init_schema()
    sid = snapshot_id or (db.get_latest_snapshot() or {}).get("id")
    if sid is None:
        return {"syscalls": 0, "links": 0, "overlay_applied": 0}

    root = Path(repo_root).resolve()
    c_files = _collect_syscall_files(root)
    struct_id_by_name = _preload_canonical_structs(db, sid)
    plumbing_set = set(PLUMBING_STRUCTS)
    fn_struct_map = _preload_fn_struct_map(db, sid, plumbing_set)

    extracted: dict[str, dict[str, Any]] = {}

    for c_path in c_files:
        try:
            text = c_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "SYSCALL_DEFINE" not in text:
            continue

        masked = _mask_c_text(text)
        lines = text.splitlines()
        line_offsets: list[int] = [0]
        pos = 0
        for ln in text.splitlines(keepends=True):
            pos += len(ln)
            line_offsets.append(pos)

        rel_file = c_path.resolve().relative_to(root).as_posix()

        for m in _SYSCALL_DEF_RE.finditer(masked):
            arity = int(m.group(1))
            open_paren = m.end() - 1
            close_paren = _find_matching_paren(masked, open_paren)
            if close_paren is None:
                continue

            raw_args = text[open_paren + 1 : close_paren]
            parts = _split_macro_args(raw_args)
            if not parts:
                continue
            sc_name = parts[0].strip()
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", sc_name):
                continue
            if sc_name in extracted:
                continue

            tail = masked[close_paren + 1 : close_paren + 120]
            brace_rel = tail.find("{")
            if brace_rel == -1:
                continue
            open_brace = close_paren + 1 + brace_rel
            close_brace = _find_matching_brace(masked, open_brace)
            if close_brace is None:
                continue

            start_line_0 = bisect.bisect_right(line_offsets, m.start()) - 1
            end_line_0 = bisect.bisect_right(line_offsets, close_brace) - 1
            if end_line_0 - start_line_0 > 400:
                continue

            src = "\n".join(lines[start_line_0 : end_line_0 + 1]).strip()
            if not src:
                continue
            comment = _extract_preceding_comment(lines, start_line_0 + 1)
            signature = _build_syscall_signature(sc_name, arity, raw_args)
            masked_body = masked[open_brace : close_brace + 1]
            body_links = _collect_body_links(
                masked_body, struct_id_by_name, fn_struct_map, plumbing_set
            )

            extracted[sc_name] = {
                "name": sc_name,
                "signature": signature,
                "def_file": rel_file,
                "def_line": start_line_0 + 1,
                "def_end_line": end_line_0 + 1,
                "summary": "",
                "doc_comment": comment,
                "source_code": src,
                "links": body_links,
            }

    # Apply curated overlay summaries and verified struct links
    overlay_applied = 0
    if overlay_path and Path(overlay_path).is_file():
        ov = yaml.safe_load(Path(overlay_path).read_text(encoding="utf-8")) or {}
        sc_ov = ov.get("syscalls") or {}
        for sc_name, cfg in sc_ov.items():
            entry = extracted.get(sc_name)
            if not entry:
                continue
            overlay_applied += 1
            if cfg.get("summary"):
                entry["summary"] = str(cfg["summary"]).strip()
            for st_item in cfg.get("structs") or []:
                if isinstance(st_item, str):
                    st_name, reason = st_item, "curated syscall mapping"
                else:
                    st_name = str(st_item.get("name") or "").strip()
                    reason = str(st_item.get("reason") or "curated syscall mapping").strip()
                target_sid = struct_id_by_name.get(st_name)
                if target_sid is not None:
                    entry["links"][target_sid] = (reason, "manual", "verified")

    total_links = 0
    with db.conn:
        db.conn.execute(
            "DELETE FROM syscall_struct_links WHERE syscall_id IN (SELECT id FROM syscalls WHERE snapshot_id = ?)",
            (sid,),
        )
        db.conn.execute("DELETE FROM syscalls WHERE snapshot_id = ?", (sid,))

        for sc in extracted.values():
            cur = db.conn.execute(
                """
                INSERT INTO syscalls (
                    snapshot_id, name, signature, def_file, def_line, def_end_line,
                    summary, doc_comment, source_code
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    sc["name"],
                    sc["signature"],
                    sc["def_file"],
                    sc["def_line"],
                    sc["def_end_line"],
                    sc["summary"],
                    sc["doc_comment"],
                    sc["source_code"],
                ),
            )
            assert cur.lastrowid is not None
            sc_id = int(cur.lastrowid)
            for target_sid, (reason, source, conf) in sc["links"].items():
                db.conn.execute(
                    """
                    INSERT OR IGNORE INTO syscall_struct_links (
                        syscall_id, struct_id, reason, source, confidence
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (sc_id, target_sid, reason, source, conf),
                )
                total_links += 1

    return {
        "syscalls": len(extracted),
        "links": total_links,
        "overlay_applied": overlay_applied,
    }
