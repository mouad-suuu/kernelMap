"""Clang AST indexer for C codebases using compile_commands.json."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import clang.cindex as ci

from .db import Database
from .source_resolver import resolve_missing_function_bodies

DEFAULT_EXCLUDES = ("drivers/", "sound/", "samples/", "tools/", "Documentation/")

INTRUSIVE_LIST_NAMES = {"list_head", "hlist_head", "hlist_node"}
INTRUSIVE_RB_NAMES = {"rb_node", "rb_root", "rb_root_cached"}

NOISE_FN_RE = re.compile(
    r"^(__SCT__|__traceiter_|__probestub_|trace_|perf_trace_|rust_do_trace_|"
    r"__bpf_trace_|__se_sys_|__do_sys_|__ia32_sys_|__x64_sys_|__pfx_|__crc_|"
    r"__UNIQUE_ID_|__check_|__compiletime_assert)"
)

INIT_NAME_RE = re.compile(
    r"(^|_)(init|alloc|create|new|setup|ctor|make|zalloc|clone|dup|open|prepare)(_|$)",
    re.IGNORECASE,
)
DESTROY_NAME_RE = re.compile(
    r"(^|_)(free|destroy|put|release|cleanup|teardown|exit|close|drop|kill|uninit)(_|$)",
    re.IGNORECASE,
)
INIT_BODY_RE = re.compile(
    r"\b(memset|kzalloc|kmem_cache_alloc|kmem_cache_zalloc|kmalloc|kvzalloc|calloc|vzalloc)\s*\("
)
DESTROY_BODY_RE = re.compile(
    r"\b(kfree|kmem_cache_free|kvfree|vfree|free)\s*\("
)

STRIP_EXACT_FLAGS = {
    "-c",
    "-Werror",
    "-mrecord-mcount",
    "-fconserve-stack",
    "-mskip-rax-setup",
    "-fno-allow-store-data-races",
    "-mno-fp-ret-in-387",
    "-mpreferred-stack-boundary=3",
    "-mindirect-branch=thunk-extern",
    "-mindirect-branch-register",
    "-mindirect-branch-cs-prefix",
    "-fno-delete-null-pointer-checks",
    "-femit-struct-debug-baseonly",
    "-fno-var-tracking-assignments",
    "-fmacro-prefix-map",
}

STRIP_PREFIX_FLAGS = (
    "-Wp,-MMD",
    "-Wp,-MT",
    "-Wp,-MD",
    "-Wa,",
    "-Werror=",
    "-fzero-call-used-regs=",
    "-fmin-function-alignment=",
    "-falign-jumps=",
    "-falign-loops=",
    "-mharden-sls=",
    "-mfunction-return=",
    "-mindirect-branch",
    "-fsanitize=",
    "-fpatchable-function-entry=",
    "-fmacro-prefix-map=",
    "-fdebug-prefix-map=",
    "-ffile-prefix-map=",
    "-gsplit-dwarf",
    "-gdwarf",
    "-g",
    "-O",
)

LIBCLANG_CANDIDATES = (
    "/usr/lib/llvm-21/lib/libclang-21.so.21",
    "/usr/lib/x86_64-linux-gnu/libclang-21.so.21",
    "/usr/lib/llvm-20/lib/libclang-20.so.20",
    "/usr/lib/llvm-19/lib/libclang-19.so.19",
    "/usr/lib/llvm-18/lib/libclang-18.so.18",
)

_WORKER_INITIALIZED = False
_CLANG_RESOURCE_DIR: str | None = None


def configure_libclang() -> None:
    """Configure clang.cindex to use system libclang matching clang if available."""
    global _WORKER_INITIALIZED
    if _WORKER_INITIALIZED:
        return
    if not ci.Config.loaded:
        env_lib = os.environ.get("LIBCLANG_PATH")
        if env_lib and Path(env_lib).exists():
            ci.Config.set_library_file(env_lib)
        else:
            for cand in LIBCLANG_CANDIDATES:
                if Path(cand).exists():
                    ci.Config.set_library_file(cand)
                    break
    _WORKER_INITIALIZED = True


def get_clang_resource_dir() -> str | None:
    global _CLANG_RESOURCE_DIR
    if _CLANG_RESOURCE_DIR is not None:
        return _CLANG_RESOURCE_DIR or None
    for compiler in ("clang", "clang-21"):
        try:
            out = subprocess.check_output(
                [compiler, "-print-resource-dir"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=5,
            ).strip()
            if out and Path(out, "include").is_dir():
                _CLANG_RESOURCE_DIR = out
                return out
        except Exception:
            continue
    _CLANG_RESOURCE_DIR = ""
    return None


def get_compiler_version() -> str:
    try:
        out = subprocess.check_output(
            ["clang", "--version"], stderr=subprocess.DEVNULL, text=True, timeout=5
        )
        return out.splitlines()[0].strip() if out else ""
    except Exception:
        return ""


def get_git_commit(repo_root: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
    except Exception:
        return ""


def get_config_hash(repo_root: Path) -> str:
    cfg = repo_root / ".config"
    if cfg.is_file():
        return hashlib.sha256(cfg.read_bytes()).hexdigest()[:16]
    return ""


def get_kernel_version(repo_root: Path) -> str:
    makefile = repo_root / "Makefile"
    if not makefile.is_file():
        return ""
    fields: dict[str, str] = {}
    try:
        with makefile.open("r", encoding="utf-8", errors="ignore") as f:
            for idx, line in enumerate(f):
                if idx >= 30:
                    break
                m = re.match(r"^(VERSION|PATCHLEVEL|SUBLEVEL|EXTRAVERSION)\s*=\s*(.*)$", line)
                if m:
                    fields[m.group(1)] = m.group(2).strip()
    except OSError:
        return ""
    version = fields.get("VERSION", "")
    patchlevel = fields.get("PATCHLEVEL", "")
    if not (version.isdigit() and patchlevel.isdigit()):
        return ""
    sublevel = fields.get("SUBLEVEL", "") or "0"
    extraversion = fields.get("EXTRAVERSION", "")
    return f"{version}.{patchlevel}.{sublevel}{extraversion}"


def _rel_path(path_str: str, repo_root: Path) -> str:
    if not path_str:
        return ""
    try:
        p = Path(path_str).resolve()
        rr = repo_root.resolve()
        return p.relative_to(rr).as_posix()
    except Exception:
        return path_str.replace("\\", "/")


def _matches_scope(
    rel_file: str,
    include_prefixes: tuple[str, ...],
    exclude_prefixes: tuple[str, ...],
) -> bool:
    norm = rel_file.lstrip("./")
    for ex in exclude_prefixes:
        if ex and norm.startswith(ex.lstrip("./")):
            return False
    if include_prefixes:
        return any(norm.startswith(inc.lstrip("./")) for inc in include_prefixes if inc)
    return True


def sanitize_compile_args(
    entry: dict[str, Any], resource_dir: str | None = None
) -> tuple[str, list[str]]:
    """Return (source_file_abs, cleaned_clang_args) for a compile_commands entry."""
    directory = Path(entry["directory"]).resolve()
    raw_file = entry["file"]
    src_path = Path(raw_file)
    if not src_path.is_absolute():
        src_path = (directory / src_path).resolve()
    else:
        src_path = src_path.resolve()

    if "arguments" in entry and entry["arguments"]:
        tokens = list(entry["arguments"])
    else:
        tokens = shlex.split(entry.get("command", ""))

    # Drop compiler executable
    if tokens:
        tokens = tokens[1:]

    cleaned: list[str] = []
    skip_next = False
    path_flags_two_tok = {"-I", "-isystem", "-include", "-imacros", "-iquote", "-idirafter"}

    def _resolve_dir_arg(val: str) -> str:
        p = Path(val)
        return str((directory / p).resolve()) if not p.is_absolute() else val

    for idx, tok in enumerate(tokens):
        if skip_next:
            skip_next = False
            continue

        if tok == "-o":
            skip_next = True
            continue
        if tok.startswith("-o") and len(tok) > 2:
            continue
        if tok in STRIP_EXACT_FLAGS:
            continue
        if any(tok.startswith(pref) for pref in STRIP_PREFIX_FLAGS):
            continue

        # Drop source file path token if present
        try:
            cand = Path(tok)
            cand_abs = (directory / cand).resolve() if not cand.is_absolute() else cand.resolve()
            if cand_abs == src_path:
                continue
        except Exception:
            pass

        if tok in path_flags_two_tok and idx + 1 < len(tokens):
            cleaned.append(tok)
            cleaned.append(_resolve_dir_arg(tokens[idx + 1]))
            skip_next = True
            continue

        matched_attached = False
        for pf in ("-I", "-isystem", "-include", "-imacros", "-iquote"):
            if tok.startswith(pf) and len(tok) > len(pf):
                cleaned.append(pf + _resolve_dir_arg(tok[len(pf) :]))
                matched_attached = True
                break
        if matched_attached:
            continue

        cleaned.append(tok)

    if resource_dir:
        cleaned.extend(["-isystem", str(Path(resource_dir) / "include")])
    cleaned.extend(["-Wno-everything", "-fparse-all-comments"])
    return str(src_path), cleaned


class _SourceReader:
    """Caches file bytes and line offsets inside a single worker process."""

    def __init__(self) -> None:
        self._bytes: dict[str, bytes] = {}
        self._lines: dict[str, list[str]] = {}

    def _load(self, path_str: str) -> bytes:
        data = self._bytes.get(path_str)
        if data is None:
            try:
                data = Path(path_str).read_bytes()
            except OSError:
                data = b""
            self._bytes[path_str] = data
        return data

    def slice_extent(self, extent: Any) -> str:
        sf = extent.start.file
        ef = extent.end.file
        if not sf or not ef or sf.name != ef.name:
            return ""
        data = self._load(sf.name)
        start = max(0, int(extent.start.offset))
        end = min(len(data), int(extent.end.offset))
        if end <= start:
            return ""
        return data[start:end].decode("utf-8", errors="replace")

    def get_lines(self, path_str: str) -> list[str]:
        lines = self._lines.get(path_str)
        if lines is None:
            data = self._load(path_str)
            lines = data.decode("utf-8", errors="replace").splitlines()
            self._lines[path_str] = lines
        return lines

    def extract_comment(self, cursor: Any) -> str:
        raw = cursor.raw_comment
        if raw:
            return raw.strip()
        loc = cursor.extent.start
        if not loc.file:
            return ""
        lines = self.get_lines(loc.file.name)
        idx = int(loc.line) - 2  # 0-based line above declaration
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
                    # Single-line /* ... */ comment above; keep scanning upward if stacked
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


@dataclass
class ExtractedField:
    temp_id: int
    parent_temp_id: int | None
    name: str
    dot_path: str
    type_spelling: str
    canonical_type: str
    target_struct_usr: str | None
    edge_kind: str
    offset_bits: int | None
    size_bits: int | None
    is_const: int
    raw_comment: str
    field_order: int


@dataclass
class ExtractedStruct:
    usr: str
    name: str
    kind: str
    defining_file: str
    defining_line: int
    end_line: int
    size_bytes: int | None
    raw_comment: str
    source_code: str
    is_anonymous: int
    is_definition: bool
    fields: list[ExtractedField] = field(default_factory=list)


@dataclass
class ExtractedFunctionLink:
    struct_usr: str
    role: str
    param_name: str
    is_const: int
    source: str
    confidence: str


@dataclass
class ExtractedFunction:
    usr: str
    name: str
    return_type: str
    signature: str
    decl_file: str
    decl_line: int | None
    def_file: str
    def_line: int | None
    def_end_line: int | None
    decl_comment: str
    def_comment: str
    source_code: str
    is_static_inline: int
    visibility: str = "c_static"
    source_origin: str = "clang_ast"
    links: list[ExtractedFunctionLink] = field(default_factory=list)


def _classify_visibility(
    decl_file: str, def_file: str, is_static_inline: int
) -> str:
    def _is_public_hdr(p: str) -> bool:
        return p.endswith(".h") and (p.startswith("include/") or "/include/" in p)

    if is_static_inline and (_is_public_hdr(def_file) or _is_public_hdr(decl_file)):
        return "inline_helper"
    if _is_public_hdr(decl_file) and not is_static_inline:
        return "public_api"
    if decl_file.endswith(".h") or def_file.endswith(".h"):
        return "subsystem_header"
    return "c_static"


def _strip_struct_prefix(name: str) -> str:
    n = name.strip()
    for p in ("struct ", "union "):
        if n.startswith(p):
            return n[len(p) :].strip()
    return n


def _peel_struct_from_type(clang_type: Any) -> tuple[Any | None, int, bool]:
    """
    Inspect a clang Type to see if it refers to a struct/union (directly or via pointers).
    Returns (decl_cursor, pointer_depth, is_const) or (None, 0, False).
    """
    if clang_type is None:
        return None, 0, False

    t = clang_type.get_canonical()
    pointer_depth = 0
    is_const = bool(t.is_const_qualified())

    while t.kind == ci.TypeKind.POINTER and pointer_depth < 3:
        pointer_depth += 1
        t = t.get_pointee()
        if pointer_depth == 1:
            is_const = bool(t.is_const_qualified())

    if t.kind in (ci.TypeKind.FUNCTIONPROTO, ci.TypeKind.FUNCTIONNOPROTO):
        return None, pointer_depth, is_const

    if t.kind == ci.TypeKind.ELABORATED:
        t = t.get_canonical()

    if t.kind == ci.TypeKind.RECORD:
        decl = t.get_declaration()
        if decl and decl.kind in (ci.CursorKind.STRUCT_DECL, ci.CursorKind.UNION_DECL):
            defn = decl.get_definition() or decl
            return defn, pointer_depth, is_const

    return None, pointer_depth, is_const


def _classify_field_type(
    field_type: Any,
    ensure_stub_fn: Any,
) -> tuple[str | None, str, int]:
    """Return (target_struct_usr, edge_kind, is_const)."""
    canonical = field_type.get_canonical()
    is_const = bool(canonical.is_const_qualified())

    # Function pointer check
    if canonical.kind == ci.TypeKind.POINTER:
        pt = canonical.get_pointee().get_canonical()
        if pt.kind in (ci.TypeKind.FUNCTIONPROTO, ci.TypeKind.FUNCTIONNOPROTO):
            return None, "func_ptr", is_const

    # Array check
    if canonical.kind in (
        ci.TypeKind.CONSTANTARRAY,
        ci.TypeKind.INCOMPLETEARRAY,
        ci.TypeKind.VARIABLEARRAY,
    ):
        elem = canonical.element_type
        while elem.kind in (
            ci.TypeKind.CONSTANTARRAY,
            ci.TypeKind.INCOMPLETEARRAY,
            ci.TypeKind.VARIABLEARRAY,
        ):
            elem = elem.element_type
        decl, _, elem_const = _peel_struct_from_type(elem)
        if decl is not None and not decl.is_anonymous():
            usr = ensure_stub_fn(decl)
            return usr, "array", int(is_const or elem_const)
        return None, "primitive", int(is_const)

    decl, depth, pt_const = _peel_struct_from_type(canonical)
    if decl is None or decl.is_anonymous():
        return None, "primitive", int(is_const or pt_const)

    usr = ensure_stub_fn(decl)
    sname = _strip_struct_prefix(decl.spelling or decl.type.spelling)
    if depth >= 1:
        return usr, "pointer", int(pt_const)

    if sname in INTRUSIVE_LIST_NAMES:
        return usr, "list_head", int(is_const)
    if sname in INTRUSIVE_RB_NAMES:
        return usr, "rb_node", int(is_const)
    return usr, "embedded", int(is_const)


def _record_fields(
    record_cursor: Any,
    outer_type: Any,
    reader: _SourceReader,
    ensure_stub_fn: Any,
) -> list[ExtractedField]:
    fields: list[ExtractedField] = []
    counter = 0

    def _next_id() -> int:
        nonlocal counter
        counter += 1
        return counter

    def _walk(
        cur: Any,
        parent_temp_id: int | None,
        dot_prefix: str,
        promoted_anonymous: bool,
    ) -> None:
        for ch in cur.get_children():
            if ch.kind in (ci.CursorKind.STRUCT_DECL, ci.CursorKind.UNION_DECL):
                # Unnamed inline anonymous struct/union container
                if ch.is_anonymous():
                    kind_label = "union" if ch.kind == ci.CursorKind.UNION_DECL else "struct"
                    tid = _next_id()
                    sz = ch.type.get_size()
                    fields.append(
                        ExtractedField(
                            temp_id=tid,
                            parent_temp_id=parent_temp_id,
                            name=f"<anon {kind_label}>",
                            dot_path=f"{dot_prefix}<anon {kind_label}>",
                            type_spelling=f"anonymous {kind_label}",
                            canonical_type=ch.type.get_canonical().spelling,
                            target_struct_usr=None,
                            edge_kind="embedded",
                            offset_bits=None,
                            size_bits=sz * 8 if sz >= 0 else None,
                            is_const=0,
                            raw_comment=reader.extract_comment(ch),
                            field_order=len(fields),
                        )
                    )
                    _walk(ch, tid, dot_prefix, True)
                continue

            if ch.kind != ci.CursorKind.FIELD_DECL:
                continue

            fname = ch.spelling or "<unnamed>"
            dot_path = f"{dot_prefix}{fname}" if dot_prefix else fname
            ft = ch.type
            ct = ft.get_canonical()
            target_usr, edge_kind, is_const = _classify_field_type(ft, ensure_stub_fn)

            # Bit offset relative to outer struct
            off_bits: int | None = None
            if promoted_anonymous or parent_temp_id is None:
                raw_off = outer_type.get_offset(ch.spelling) if ch.spelling else -1
                if raw_off >= 0:
                    off_bits = int(raw_off)
            if off_bits is None:
                local_off = ch.get_field_offsetof()
                if local_off >= 0 and parent_temp_id is None:
                    off_bits = int(local_off)

            if ch.is_bitfield():
                sz_bits = int(ch.get_bitfield_width())
            else:
                sz_bytes = ct.get_size()
                sz_bits = int(sz_bytes * 8) if sz_bytes >= 0 else None

            tid = _next_id()
            fields.append(
                ExtractedField(
                    temp_id=tid,
                    parent_temp_id=parent_temp_id,
                    name=fname,
                    dot_path=dot_path,
                    type_spelling=ft.spelling,
                    canonical_type=ct.spelling,
                    target_struct_usr=target_usr,
                    edge_kind=edge_kind,
                    offset_bits=off_bits,
                    size_bits=sz_bits,
                    is_const=is_const,
                    raw_comment=reader.extract_comment(ch),
                    field_order=len(fields),
                )
            )

            # Named field whose type is an anonymous struct/union: flatten its inner fields
            decl = ct.get_declaration()
            if (
                ct.kind == ci.TypeKind.RECORD
                and decl
                and decl.is_anonymous()
                and decl.is_definition()
            ):
                _walk(decl, tid, f"{dot_path}.", False)

    _walk(record_cursor, None, "", False)

    # Backfill container offset from its first child field that has a known offset
    offset_by_tid = {f.temp_id: f.offset_bits for f in fields}
    for f in fields:
        if f.offset_bits is None and f.name.startswith("<anon "):
            child_offs = [
                c.offset_bits
                for c in fields
                if c.parent_temp_id == f.temp_id and c.offset_bits is not None
            ]
            if child_offs:
                f.offset_bits = min(child_offs)
                offset_by_tid[f.temp_id] = f.offset_bits

    return fields


def _process_translation_unit(
    task: tuple[dict[str, Any], str, tuple[str, ...], tuple[str, ...], str | None, bool],
) -> dict[str, Any]:
    """Worker entrypoint: parse one TU and return deduplicated local structs & functions."""
    entry, repo_root_str, include_prefixes, exclude_prefixes, resource_dir, header_structs_only = task
    configure_libclang()
    repo_root = Path(repo_root_str)
    src_abs, args = sanitize_compile_args(entry, resource_dir=resource_dir)
    tu_rel = _rel_path(src_abs, repo_root)

    idx = ci.Index.create()
    try:
        tu = idx.parse(src_abs, args=args, options=0)
    except Exception as exc:
        return {"file": tu_rel, "error": str(exc), "structs": {}, "functions": {}}

    reader = _SourceReader()
    structs: dict[str, ExtractedStruct] = {}
    functions: dict[str, ExtractedFunction] = {}

    def _ensure_stub(decl_cursor: Any) -> str:
        usr = decl_cursor.get_usr()
        if usr in structs:
            return usr
        kind = "union" if decl_cursor.kind == ci.CursorKind.UNION_DECL else "struct"
        name = _strip_struct_prefix(decl_cursor.spelling or decl_cursor.type.spelling)
        loc = decl_cursor.location
        dfile = _rel_path(loc.file.name, repo_root) if loc.file else ""
        dline = int(loc.line or 0)
        structs[usr] = ExtractedStruct(
            usr=usr,
            name=name or "<unnamed>",
            kind=kind,
            defining_file=dfile,
            defining_line=dline,
            end_line=int(decl_cursor.extent.end.line or dline),
            size_bytes=None,
            raw_comment="",
            source_code="",
            is_anonymous=1 if decl_cursor.is_anonymous() else 0,
            is_definition=False,
            fields=[],
        )
        return usr

    def _handle_record(cursor: Any) -> None:
        if not cursor.is_definition() or cursor.is_anonymous():
            return
        usr = cursor.get_usr()
        if not usr:
            return
        existing = structs.get(usr)
        if existing and existing.is_definition:
            return

        loc = cursor.location
        if not loc.file:
            return
        defining_file = _rel_path(loc.file.name, repo_root)
        # Skip system headers outside repo_root
        if defining_file.startswith("/") and not defining_file.startswith(str(repo_root)):
            return
        if header_structs_only and defining_file.endswith(".c"):
            return

        name = _strip_struct_prefix(cursor.spelling or cursor.type.spelling)
        if not name or name.startswith("("):
            return

        kind = "union" if cursor.kind == ci.CursorKind.UNION_DECL else "struct"
        sz = cursor.type.get_size()
        size_bytes = int(sz) if sz >= 0 else None

        fields = _record_fields(cursor, cursor.type, reader, _ensure_stub)
        structs[usr] = ExtractedStruct(
            usr=usr,
            name=name,
            kind=kind,
            defining_file=defining_file,
            defining_line=int(cursor.extent.start.line or loc.line or 0),
            end_line=int(cursor.extent.end.line or loc.line or 0),
            size_bytes=size_bytes,
            raw_comment=reader.extract_comment(cursor),
            source_code=reader.slice_extent(cursor.extent),
            is_anonymous=0,
            is_definition=True,
            fields=fields,
        )

    def _handle_function(cursor: Any) -> None:
        name = cursor.spelling
        if not name or name.startswith("__builtin_") or NOISE_FN_RE.match(name):
            return
        usr = cursor.get_usr()
        if not usr:
            return
        loc = cursor.location
        if not loc.file:
            return
        rel_file = _rel_path(loc.file.name, repo_root)
        if rel_file.startswith("/") and not rel_file.startswith(str(repo_root)):
            return

        is_def = bool(cursor.is_definition())

        links: list[ExtractedFunctionLink] = []
        primary_init_target: str | None = None
        first_mutable_param_usr: str | None = None
        first_any_param_usr: str | None = None

        ret_type = cursor.result_type
        ret_decl, ret_depth, _ = _peel_struct_from_type(ret_type)
        if ret_decl is not None and not ret_decl.is_anonymous() and ret_depth in (0, 1):
            r_usr = _ensure_stub(ret_decl)
            primary_init_target = r_usr
            links.append(
                ExtractedFunctionLink(
                    struct_usr=r_usr,
                    role="returns",
                    param_name="",
                    is_const=0,
                    source="clang_ast",
                    confidence="exact",
                )
            )

        arg_sigs: list[str] = []
        for idx_arg, arg in enumerate(cursor.get_arguments()):
            arg_name = arg.spelling or f"arg{idx_arg}"
            arg_sigs.append(f"{arg.type.spelling} {arg.spelling}".strip())
            adecl, adepth, aconst = _peel_struct_from_type(arg.type)
            if adecl is not None and not adecl.is_anonymous():
                a_usr = _ensure_stub(adecl)
                if adepth == 2:
                    if primary_init_target is None:
                        primary_init_target = a_usr
                    links.append(
                        ExtractedFunctionLink(
                            struct_usr=a_usr,
                            role="out_param",
                            param_name=arg_name,
                            is_const=0,
                            source="clang_ast",
                            confidence="exact",
                        )
                    )
                elif adepth in (0, 1):
                    if first_any_param_usr is None:
                        first_any_param_usr = a_usr
                    if not aconst and first_mutable_param_usr is None:
                        first_mutable_param_usr = a_usr
                    links.append(
                        ExtractedFunctionLink(
                            struct_usr=a_usr,
                            role="takes",
                            param_name=arg_name,
                            is_const=int(aconst),
                            source="clang_ast",
                            confidence="exact",
                        )
                    )

        # Keep functions that either touch a struct OR live inside our included TU directories
        in_included_tu = rel_file == tu_rel or _matches_scope(
            rel_file, include_prefixes, exclude_prefixes
        )
        if not links and not in_included_tu:
            return

        signature = f"{ret_type.spelling} {name}({', '.join(arg_sigs) or 'void'})"
        comment = reader.extract_comment(cursor)
        src = reader.slice_extent(cursor.extent) if is_def else ""

        # Heuristic initializes / destroys tags
        init_target = primary_init_target or first_mutable_param_usr
        if init_target and (
            INIT_NAME_RE.search(name) or (src and INIT_BODY_RE.search(src))
        ):
            links.append(
                ExtractedFunctionLink(
                    struct_usr=init_target,
                    role="initializes",
                    param_name="",
                    is_const=0,
                    source="heuristic",
                    confidence="heuristic",
                )
            )

        destroy_target = first_mutable_param_usr or first_any_param_usr
        if destroy_target and (
            DESTROY_NAME_RE.search(name) or (src and DESTROY_BODY_RE.search(src))
        ):
            links.append(
                ExtractedFunctionLink(
                    struct_usr=destroy_target,
                    role="destroys",
                    param_name="",
                    is_const=0,
                    source="heuristic",
                    confidence="heuristic",
                )
            )

        is_static_inline = int(
            is_def
            and cursor.storage_class == ci.StorageClass.STATIC
            and (rel_file.endswith(".h") or "inline" in src.split("{", 1)[0])
        )

        fn = functions.get(usr)
        if fn is None:
            decl_f = rel_file if not is_def else ""
            def_f = rel_file if is_def else ""
            fn = ExtractedFunction(
                usr=usr,
                name=name,
                return_type=ret_type.spelling,
                signature=signature,
                decl_file=decl_f,
                decl_line=int(loc.line) if not is_def else None,
                def_file=def_f,
                def_line=int(cursor.extent.start.line) if is_def else None,
                def_end_line=int(cursor.extent.end.line) if is_def else None,
                decl_comment=comment if not is_def else "",
                def_comment=comment if is_def else "",
                source_code=src,
                is_static_inline=is_static_inline,
                visibility=_classify_visibility(decl_f, def_f, is_static_inline),
                source_origin="clang_ast",
                links=links,
            )
            functions[usr] = fn
        else:
            if is_def and not fn.source_code:
                fn.def_file = rel_file
                fn.def_line = int(cursor.extent.start.line)
                fn.def_end_line = int(cursor.extent.end.line)
                fn.def_comment = comment or fn.def_comment
                fn.source_code = src
                fn.is_static_inline = is_static_inline
            elif not is_def and not fn.decl_file:
                fn.decl_file = rel_file
                fn.decl_line = int(loc.line)
                fn.decl_comment = comment or fn.decl_comment
            fn.visibility = _classify_visibility(
                fn.decl_file, fn.def_file, fn.is_static_inline
            )
            existing_link_keys = {(l.struct_usr, l.role, l.param_name) for l in fn.links}
            for l in links:
                k = (l.struct_usr, l.role, l.param_name)
                if k not in existing_link_keys:
                    fn.links.append(l)
                    existing_link_keys.add(k)

    def _visit(cursor: Any) -> None:
        for ch in cursor.get_children():
            kind = ch.kind
            if kind in (ci.CursorKind.STRUCT_DECL, ci.CursorKind.UNION_DECL):
                _handle_record(ch)
            elif kind == ci.CursorKind.FUNCTION_DECL:
                _handle_function(ch)

    _visit(tu.cursor)
    return {
        "file": tu_rel,
        "error": None,
        "structs": structs,
        "functions": functions,
    }


def index_compile_commands(
    compile_commands_path: str | Path,
    repo_root: str | Path,
    db_path: str | Path,
    overlay_path: str | Path | None = None,
    include_prefixes: tuple[str, ...] = (),
    exclude_prefixes: tuple[str, ...] = DEFAULT_EXCLUDES,
    jobs: int | None = None,
    repo_name: str | None = None,
    max_tus: int | None = None,
    header_structs_only: bool = True,
    resolve_missing_bodies: bool = True,
) -> dict[str, Any]:
    """Index translation units from compile_commands.json into SQLite."""
    cc_path = Path(compile_commands_path).resolve()
    root = Path(repo_root).resolve()
    entries = json.loads(cc_path.read_text(encoding="utf-8"))

    filtered: list[dict[str, Any]] = []
    seen_files: set[str] = set()
    for entry in entries:
        raw_file = entry.get("file", "")
        if raw_file.endswith(".mod.c"):
            continue
        dir_p = Path(entry.get("directory", root))
        abs_f = Path(raw_file) if Path(raw_file).is_absolute() else (dir_p / raw_file)
        rel_f = _rel_path(str(abs_f), root)
        if rel_f in seen_files:
            continue
        if _matches_scope(rel_f, include_prefixes, exclude_prefixes):
            seen_files.add(rel_f)
            filtered.append(entry)

    if max_tus is not None and max_tus > 0:
        filtered = filtered[:max_tus]

    resource_dir = get_clang_resource_dir()
    workers = jobs or min(os.cpu_count() or 4, 8)
    workers = max(1, min(workers, max(1, len(filtered))))

    merged_structs: dict[str, ExtractedStruct] = {}
    merged_functions: dict[str, ExtractedFunction] = {}
    tu_errors: list[tuple[str, str]] = []

    tasks = [
        (
            entry,
            str(root),
            include_prefixes,
            exclude_prefixes,
            resource_dir,
            header_structs_only,
        )
        for entry in filtered
    ]

    if workers == 1:
        results = [_process_translation_unit(t) for t in tasks]
    else:
        results = []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_process_translation_unit, t) for t in tasks]
            for fut in as_completed(futs):
                results.append(fut.result())

    for res in results:
        if res.get("error"):
            tu_errors.append((res["file"], res["error"]))
        for usr, st in res["structs"].items():
            prev = merged_structs.get(usr)
            if prev is None:
                merged_structs[usr] = st
            elif st.is_definition and not prev.is_definition:
                merged_structs[usr] = st
            elif (
                st.is_definition
                and prev.is_definition
                and len(st.fields) > len(prev.fields)
            ):
                merged_structs[usr] = st
            elif st.is_definition and prev.is_definition and st.raw_comment and not prev.raw_comment:
                prev.raw_comment = st.raw_comment

        for usr, fn in res["functions"].items():
            prev_fn = merged_functions.get(usr)
            if prev_fn is None:
                merged_functions[usr] = fn
            else:
                if fn.source_code and not prev_fn.source_code:
                    prev_fn.def_file = fn.def_file
                    prev_fn.def_line = fn.def_line
                    prev_fn.def_end_line = fn.def_end_line
                    prev_fn.def_comment = fn.def_comment or prev_fn.def_comment
                    prev_fn.source_code = fn.source_code
                    prev_fn.is_static_inline = fn.is_static_inline
                if fn.decl_file and not prev_fn.decl_file:
                    prev_fn.decl_file = fn.decl_file
                    prev_fn.decl_line = fn.decl_line
                    prev_fn.decl_comment = fn.decl_comment or prev_fn.decl_comment
                if fn.def_comment and not prev_fn.def_comment:
                    prev_fn.def_comment = fn.def_comment
                if fn.decl_comment and not prev_fn.decl_comment:
                    prev_fn.decl_comment = fn.decl_comment
                prev_fn.visibility = _classify_visibility(
                    prev_fn.decl_file, prev_fn.def_file, prev_fn.is_static_inline
                )
                existing_keys = {
                    (l.struct_usr, l.role, l.param_name) for l in prev_fn.links
                }
                for l in fn.links:
                    k = (l.struct_usr, l.role, l.param_name)
                    if k not in existing_keys:
                        prev_fn.links.append(l)
                        existing_keys.add(k)

    resolver_stats = (
        resolve_missing_function_bodies(root, merged_functions, exclude_prefixes)
        if resolve_missing_bodies
        else {"candidates": 0, "resolved": 0, "files_scanned": 0}
    )

    # Persist into SQLite
    db = Database(db_path)
    try:
        db.init_schema()
        db.clear_all()
        scope_info: dict[str, Any] = {
            "include": list(include_prefixes),
            "exclude": list(exclude_prefixes),
            "tus_total": len(entries),
            "tus_indexed": len(filtered),
            "header_structs_only": header_structs_only,
            "source_resolver": resolver_stats,
        }
        if kv := get_kernel_version(root):
            scope_info["kernel_version"] = kv

        snapshot_id = db.create_snapshot(
            repo_name=repo_name or root.name,
            repo_commit=get_git_commit(root),
            config_hash=get_config_hash(root),
            arch=os.uname().machine,
            compiler_version=get_compiler_version(),
            scope=scope_info,
        )

        usr_to_struct_id: dict[str, int] = {}
        with db.conn:
            for usr, st in merged_structs.items():
                cur = db.conn.execute(
                    """
                    INSERT INTO structs (
                        snapshot_id, usr, name, kind, defining_file, defining_line,
                        end_line, size_bytes, raw_comment, source_code, is_anonymous,
                        verification_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unverified')
                    """,
                    (
                        snapshot_id,
                        usr,
                        st.name,
                        st.kind,
                        st.defining_file,
                        st.defining_line,
                        st.end_line,
                        st.size_bytes,
                        st.raw_comment,
                        st.source_code,
                        st.is_anonymous,
                    ),
                )
                assert cur.lastrowid is not None
                usr_to_struct_id[usr] = int(cur.lastrowid)

            # Insert fields + collect struct_edges
            edge_rows: set[tuple[int, int | None, int, str, str, str, str]] = set()
            for usr, st in merged_structs.items():
                sid = usr_to_struct_id[usr]
                temp_to_field_id: dict[int, int] = {}
                for fld in st.fields:
                    parent_db_id = (
                        temp_to_field_id.get(fld.parent_temp_id)
                        if fld.parent_temp_id is not None
                        else None
                    )
                    target_db_id = (
                        usr_to_struct_id.get(fld.target_struct_usr)
                        if fld.target_struct_usr
                        else None
                    )
                    fcur = db.conn.execute(
                        """
                        INSERT INTO fields (
                            struct_id, parent_field_id, name, dot_path, type_spelling,
                            canonical_type, target_struct_id, edge_kind, offset_bits,
                            size_bits, is_const, raw_comment, field_order
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            sid,
                            parent_db_id,
                            fld.name,
                            fld.dot_path,
                            fld.type_spelling,
                            fld.canonical_type,
                            target_db_id,
                            fld.edge_kind,
                            fld.offset_bits,
                            fld.size_bits,
                            fld.is_const,
                            fld.raw_comment,
                            fld.field_order,
                        ),
                    )
                    assert fcur.lastrowid is not None
                    fid = int(fcur.lastrowid)
                    temp_to_field_id[fld.temp_id] = fid

                    if target_db_id is not None and fld.edge_kind in (
                        "embedded",
                        "pointer",
                        "array",
                        "list_head",
                        "rb_node",
                    ):
                        edge_rows.add(
                            (
                                sid,
                                fid,
                                target_db_id,
                                fld.edge_kind,
                                fld.dot_path,
                                "clang_ast",
                                "exact",
                            )
                        )

            for er in edge_rows:
                db.conn.execute(
                    """
                    INSERT OR IGNORE INTO struct_edges (
                        from_struct_id, from_field_id, to_struct_id,
                        kind, label, source, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    er,
                )

            # Insert functions & function_struct_links
            for usr, fn in merged_functions.items():
                fncur = db.conn.execute(
                    """
                    INSERT INTO functions (
                        snapshot_id, usr, name, return_type, signature,
                        decl_file, decl_line, def_file, def_line, def_end_line,
                        decl_comment, def_comment, source_code, is_static_inline,
                        visibility, source_origin
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot_id,
                        usr,
                        fn.name,
                        fn.return_type,
                        fn.signature,
                        fn.decl_file,
                        fn.decl_line,
                        fn.def_file,
                        fn.def_line,
                        fn.def_end_line,
                        fn.decl_comment,
                        fn.def_comment,
                        fn.source_code,
                        fn.is_static_inline,
                        fn.visibility,
                        fn.source_origin,
                    ),
                )
                assert fncur.lastrowid is not None
                fn_id = int(fncur.lastrowid)
                for link in fn.links:
                    st_id = usr_to_struct_id.get(link.struct_usr)
                    if st_id is None:
                        continue
                    db.conn.execute(
                        """
                        INSERT OR IGNORE INTO function_struct_links (
                            function_id, struct_id, role, param_name,
                            is_const, source, confidence
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            fn_id,
                            st_id,
                            link.role,
                            link.param_name,
                            link.is_const,
                            link.source,
                            link.confidence,
                        ),
                    )

        db.rebuild_fts(snapshot_id)
        overlay_stats = (
            db.apply_overlay_file(overlay_path, snapshot_id=snapshot_id)
            if overlay_path
            else {"edges_applied": 0, "notes_applied": 0, "skipped": 0}
        )
        from .syscalls import extract_syscalls_into_db

        syscall_stats = extract_syscalls_into_db(
            db, root, overlay_path=overlay_path, snapshot_id=snapshot_id
        )
        meta = db.get_meta(snapshot_id)
        return {
            "snapshot_id": snapshot_id,
            "tus_indexed": len(filtered),
            "tu_errors": tu_errors,
            "source_resolver": resolver_stats,
            "overlay": overlay_stats,
            "syscalls": syscall_stats,
            "counts": meta["counts"],
        }
    finally:
        db.close()
