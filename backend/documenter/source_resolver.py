"""Targeted .c function body & comment resolver for header-declared functions."""

from __future__ import annotations

import bisect
import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .indexer import ExtractedFunction

_MASK_COMMENTS_AND_STRINGS_RE = re.compile(
    r'/\*[\s\S]*?\*/|//[^\n]*|"(?:\\[\s\S]|[^"\\\n])*"|\'(?:\\[\s\S]|[^\'\\\n])*\'',
)

_IDENT_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")

_DEFAULT_LINUX_SUBDIRS = ("mm", "fs", "kernel", "ipc", "security", "lib", "block")

_INIT_BODY_RE = re.compile(
    r"\b(memset|kzalloc|kmem_cache_alloc|kmem_cache_zalloc|kmalloc|kvzalloc|calloc|vzalloc)\s*\("
)
_DESTROY_BODY_RE = re.compile(r"\b(kfree|kmem_cache_free|kvfree|vfree|free)\s*\(")

_DISALLOWED_DECL_START_RE = re.compile(
    r"^(?:#|return\b|if\b|else\b|for\b|while\b|switch\b|case\b|goto\b|typedef\b|struct\b\s+\w+\s*\{)"
)


def _mask_replace(m: re.Match[str]) -> str:
    s = m.group(0)
    if "\n" not in s:
        return " " * len(s)
    return "".join("\n" if ch == "\n" else " " for ch in s)


def _mask_c_text(text: str) -> str:
    """Replace comments and string/char literals with spaces while preserving newlines."""
    return _MASK_COMMENTS_AND_STRINGS_RE.sub(_mask_replace, text)


def _find_matching_paren(masked: str, open_idx: int) -> int | None:
    depth = 0
    n = min(len(masked), open_idx + 4096)
    i = open_idx
    while i < n:
        ch = masked[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        elif ch == ";" or ch == "{":
            return None
        i += 1
    return None


def _find_matching_brace(masked: str, open_idx: int, max_chars: int = 80000) -> int | None:
    depth = 0
    limit = min(len(masked), open_idx + max_chars)
    i = open_idx
    while i < limit:
        ch = masked[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _extract_preceding_comment(lines: list[str], start_line_1based: int) -> str:
    idx = start_line_1based - 2
    if idx < 0 or idx >= len(lines):
        return ""
    collected: list[str] = []
    in_block = False
    while idx >= 0:
        s = lines[idx].strip()
        if not s:
            break
        if in_block:
            collected.append(lines[idx])
            if "/*" in s:
                break
            idx -= 1
            continue
        if s.startswith("//"):
            collected.append(lines[idx])
            idx -= 1
            continue
        if s.endswith("*/"):
            collected.append(lines[idx])
            if "/*" in s:
                idx -= 1
                continue
            in_block = True
            idx -= 1
            continue
        break
    if not collected:
        return ""
    collected.reverse()
    return "\n".join(collected).strip()


def _find_decl_start_line(masked_lines: list[str], name_line_0based: int) -> int | None:
    """
    Walk upward at most 4 lines from function name to find the start of the top-level
    return-type/specifier line. Must start at column 0 and not be inside an indented block.
    """
    curr = name_line_0based
    for _ in range(5):
        if curr < 0:
            return None
        raw = masked_lines[curr]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            return None
        if curr == 0:
            start_line = curr
            break
        prev_s = masked_lines[curr - 1].strip()
        if (
            not prev_s
            or prev_s.endswith(";")
            or prev_s.endswith("}")
            or prev_s.startswith("#")
        ):
            start_line = curr
            break
        curr -= 1
    else:
        return None

    first_raw = masked_lines[start_line]
    if not first_raw or first_raw[0].isspace():
        return None
    if _DISALLOWED_DECL_START_RE.match(first_raw.strip()):
        return None
    return start_line


def _extract_definition_from_file(
    masked: str,
    lines: list[str],
    masked_lines: list[str],
    line_offsets: list[int],
    fn_name: str,
) -> tuple[int, int, str, str] | None:
    """Find a top-level definition of `fn_name` in file text; return (start_line, end_line, src, comment)."""
    pattern = re.compile(rf"\b{re.escape(fn_name)}\s*\(")
    for m in pattern.finditer(masked):
        if m.start() > 0 and masked[m.start() - 1] not in (" ", "\t", "\n", "*"):
            continue

        name_line_0 = bisect.bisect_right(line_offsets, m.start()) - 1
        start_line_0 = _find_decl_start_line(masked_lines, name_line_0)
        if start_line_0 is None:
            continue

        header_segment = masked[line_offsets[start_line_0] : m.start()]
        if any(bad in header_segment for bad in ("=", ";", "{", "}", "->")):
            continue

        open_paren = m.end() - 1
        close_paren = _find_matching_paren(masked, open_paren)
        if close_paren is None:
            continue

        tail = masked[close_paren + 1 : close_paren + 260]
        brace_rel = tail.find("{")
        semi_rel = tail.find(";")
        if brace_rel == -1:
            continue
        if semi_rel != -1 and semi_rel < brace_rel:
            continue
        between = tail[:brace_rel].strip()
        if any(tok in between for tok in ("=", "?", "&&", "||", "->")):
            continue

        open_brace = close_paren + 1 + brace_rel
        close_brace = _find_matching_brace(masked, open_brace)
        if close_brace is None:
            continue

        end_line_0 = bisect.bisect_right(line_offsets, close_brace) - 1
        if end_line_0 - start_line_0 > 800:
            continue

        src = "\n".join(lines[start_line_0 : end_line_0 + 1]).strip()
        if not src:
            continue
        comment = _extract_preceding_comment(lines, start_line_0 + 1)
        return (start_line_0 + 1, end_line_0 + 1, src, comment)
    return None


def _collect_c_files(
    repo_root: Path,
    exclude_prefixes: tuple[str, ...],
    search_subdirs: tuple[str, ...] | None,
) -> list[Path]:
    if search_subdirs is not None:
        dirs = [repo_root / d for d in search_subdirs if (repo_root / d).is_dir()]
    elif (repo_root / "mm").is_dir() and (repo_root / "kernel").is_dir():
        dirs = [repo_root / d for d in _DEFAULT_LINUX_SUBDIRS if (repo_root / d).is_dir()]
    else:
        dirs = [repo_root]

    norm_excludes = tuple(
        ex.lstrip("./") for ex in exclude_prefixes if ex
    ) + (".git/", "Documentation/", "tools/", "samples/")

    files: list[tuple[int, str, Path]] = []
    seen: set[Path] = set()
    root_resolved = repo_root.resolve()
    for base in dirs:
        for p in base.rglob("*.c"):
            if p.name.endswith(".mod.c") or p in seen:
                continue
            try:
                rel = p.resolve().relative_to(root_resolved).as_posix()
            except Exception:
                continue
            if any(rel.startswith(ex) for ex in norm_excludes):
                continue
            seen.add(p)
            # Prioritize shallow/core files (e.g. fs/*.c before fs/ext4/*.c)
            files.append((rel.count("/"), rel, p))

    files.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in files]


def resolve_missing_function_bodies(
    repo_root: Path,
    functions_by_usr: dict[str, ExtractedFunction],
    exclude_prefixes: tuple[str, ...],
    search_subdirs: tuple[str, ...] | None = None,
) -> dict[str, int]:
    """
    Locate .c implementations and comments for header-declared functions that were
    not compiled in the scoped compile_commands.json TUs.
    """
    from .indexer import ExtractedFunctionLink

    pending_by_name: dict[str, list[ExtractedFunction]] = {}
    for fn in functions_by_usr.values():
        if fn.source_code:
            continue
        if fn.visibility not in ("public_api", "subsystem_header"):
            continue
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", fn.name):
            continue
        pending_by_name.setdefault(fn.name, []).append(fn)

    total_candidates = len(pending_by_name)
    if not total_candidates:
        return {"candidates": 0, "resolved": 0, "files_scanned": 0}

    c_files = _collect_c_files(repo_root, exclude_prefixes, search_subdirs)
    pending_names = set(pending_by_name.keys())
    resolved = 0
    files_scanned = 0
    root_resolved = repo_root.resolve()

    for c_path in c_files:
        if not pending_names:
            break
        try:
            text = c_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        files_scanned += 1

        # O(1)-per-identifier fast pre-filter
        hits = pending_names.intersection(_IDENT_CALL_RE.findall(text))
        if not hits:
            continue

        masked = _mask_c_text(text)
        lines = text.splitlines()
        masked_lines = masked.splitlines()
        line_offsets: list[int] = [0]
        pos = 0
        for ln in text.splitlines(keepends=True):
            pos += len(ln)
            line_offsets.append(pos)

        rel_file = c_path.resolve().relative_to(root_resolved).as_posix()

        for fn_name in sorted(hits):
            fn_list = pending_by_name.get(fn_name)
            if not fn_list:
                continue
            found = _extract_definition_from_file(
                masked, lines, masked_lines, line_offsets, fn_name
            )
            if not found:
                continue
            start_line, end_line, src, comment = found

            for fn in fn_list:
                fn.def_file = rel_file
                fn.def_line = start_line
                fn.def_end_line = end_line
                fn.source_code = src
                fn.source_origin = "source_lookup"
                if comment and not fn.def_comment:
                    fn.def_comment = comment

                existing_roles = {(l.struct_usr, l.role) for l in fn.links}
                primary_ret_or_out = next(
                    (l.struct_usr for l in fn.links if l.role in ("returns", "out_param")),
                    None,
                )
                first_mut_takes = next(
                    (l.struct_usr for l in fn.links if l.role == "takes" and l.is_const == 0),
                    None,
                )
                first_any_takes = next(
                    (l.struct_usr for l in fn.links if l.role == "takes"),
                    None,
                )
                init_target = primary_ret_or_out or first_mut_takes
                if (
                    init_target
                    and (init_target, "initializes") not in existing_roles
                    and _INIT_BODY_RE.search(src)
                ):
                    fn.links.append(
                        ExtractedFunctionLink(
                            struct_usr=init_target,
                            role="initializes",
                            param_name="",
                            is_const=0,
                            source="heuristic",
                            confidence="heuristic",
                        )
                    )
                destroy_target = first_mut_takes or first_any_takes
                if (
                    destroy_target
                    and (destroy_target, "destroys") not in existing_roles
                    and _DESTROY_BODY_RE.search(src)
                ):
                    fn.links.append(
                        ExtractedFunctionLink(
                            struct_usr=destroy_target,
                            role="destroys",
                            param_name="",
                            is_const=0,
                            source="heuristic",
                            confidence="heuristic",
                        )
                    )
            resolved += 1
            pending_by_name.pop(fn_name, None)
            pending_names.discard(fn_name)

    return {
        "candidates": total_candidates,
        "resolved": resolved,
        "files_scanned": files_scanned,
    }
