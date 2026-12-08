"""Independent verification checks (DWARF, optional BTF, source round-trip)."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from elftools.dwarf.dwarf_expr import DWARFExprParser
from elftools.elf.elffile import ELFFile

from .db import Database, utc_now_iso


@dataclass
class DwarfLayout:
    name: str
    kind: str  # 'struct' or 'union'
    byte_size: int
    members_byte_off: dict[str, int] = field(default_factory=dict)
    members_bit_off: dict[str, int] = field(default_factory=dict)


def _decode_member_offset(attr: Any, expr_parser: DWARFExprParser) -> int | None:
    if attr is None:
        return None
    val = attr.value
    if isinstance(val, int):
        return val
    if isinstance(val, (list, bytes, bytearray)):
        try:
            ops = expr_parser.parse_expr(val)
            if len(ops) == 1 and ops[0].op_name == "DW_OP_plus_uconst":
                return int(ops[0].args[0])
            if len(ops) == 1 and ops[0].op_name.startswith("DW_OP_const"):
                return int(ops[0].args[0])
        except Exception:
            return None
    return None


def _resolve_die_ref(die: Any, attr_name: str) -> Any | None:
    attr = die.attributes.get(attr_name)
    if not attr:
        return None
    try:
        return die.get_DIE_from_attribute(attr_name)
    except Exception:
        return None


def _collect_dwarf_members(
    die: Any,
    expr_parser: DWARFExprParser,
    base_byte_off: int,
    out_bytes: dict[str, int],
    out_bits: dict[str, int],
    depth: int = 0,
) -> None:
    if depth > 6:
        return
    for ch in die.iter_children():
        if ch.tag != "DW_TAG_member":
            continue
        name_attr = ch.attributes.get("DW_AT_name")
        loc_attr = ch.attributes.get("DW_AT_data_member_location")
        bit_off_attr = ch.attributes.get("DW_AT_data_bit_offset")
        bit_size_attr = ch.attributes.get("DW_AT_bit_size")

        local_byte_off = _decode_member_offset(loc_attr, expr_parser)
        if local_byte_off is None:
            local_byte_off = 0 if die.tag == "DW_TAG_union_type" else None

        if name_attr is None:
            # Unnamed member (likely promoted anonymous struct/union)
            if local_byte_off is None:
                continue
            target_die = _resolve_die_ref(ch, "DW_AT_type")
            if target_die and target_die.tag in (
                "DW_TAG_structure_type",
                "DW_TAG_union_type",
            ):
                _collect_dwarf_members(
                    target_die,
                    expr_parser,
                    base_byte_off + local_byte_off,
                    out_bytes,
                    out_bits,
                    depth + 1,
                )
            continue

        mname = name_attr.value
        if isinstance(mname, bytes):
            mname = mname.decode("utf-8", errors="replace")

        if bit_off_attr is not None and isinstance(bit_off_attr.value, int):
            out_bits[mname] = base_byte_off * 8 + int(bit_off_attr.value)
        elif bit_size_attr is None and local_byte_off is not None:
            abs_byte = base_byte_off + local_byte_off
            out_bytes[mname] = abs_byte
            out_bits[mname] = abs_byte * 8


def _unwrap_typedef_to_record(die: Any) -> Any | None:
    curr = die
    for _ in range(5):
        curr = _resolve_die_ref(curr, "DW_AT_type")
        if curr is None:
            return None
        if curr.tag in ("DW_TAG_structure_type", "DW_TAG_union_type"):
            if "DW_AT_declaration" in curr.attributes:
                return None
            if "DW_AT_byte_size" not in curr.attributes:
                return None
            return curr
        if curr.tag not in (
            "DW_TAG_typedef",
            "DW_TAG_const_type",
            "DW_TAG_volatile_type",
            "DW_TAG_restrict_type",
        ):
            return None
    return None


def extract_dwarf_layouts(obj_dirs: list[str | Path]) -> dict[tuple[str, str], list[DwarfLayout]]:
    """Extract struct/union byte sizes and member offsets from compiled .o files."""
    layouts: dict[tuple[str, str], list[DwarfLayout]] = {}
    seen_sigs: set[tuple[str, str, int, tuple[tuple[str, int], ...]]] = set()

    obj_files: list[Path] = []
    for d in obj_dirs:
        p = Path(d)
        if p.is_file() and p.suffix == ".o":
            obj_files.append(p)
        elif p.is_dir():
            obj_files.extend(sorted(p.rglob("*.o")))

    for obj in obj_files:
        try:
            with obj.open("rb") as f:
                elf = ELFFile(f)
                if not elf.has_dwarf_info():
                    continue
                dwarf = elf.get_dwarf_info()
                for cu in dwarf.iter_CUs():
                    expr_parser = DWARFExprParser(cu.structs)
                    for die in cu.iter_DIEs():
                        name_attr = die.attributes.get("DW_AT_name")
                        if not name_attr:
                            continue
                        record_die: Any | None = None
                        if die.tag in ("DW_TAG_structure_type", "DW_TAG_union_type"):
                            if (
                                "DW_AT_declaration" not in die.attributes
                                and "DW_AT_byte_size" in die.attributes
                            ):
                                record_die = die
                        elif die.tag == "DW_TAG_typedef":
                            record_die = _unwrap_typedef_to_record(die)

                        if record_die is None:
                            continue

                        size_attr = record_die.attributes.get("DW_AT_byte_size")
                        if not size_attr:
                            continue
                        name = name_attr.value
                        if isinstance(name, bytes):
                            name = name.decode("utf-8", errors="replace")
                        byte_size = int(size_attr.value)
                        kind = (
                            "union"
                            if record_die.tag == "DW_TAG_union_type"
                            else "struct"
                        )

                        out_bytes: dict[str, int] = {}
                        out_bits: dict[str, int] = {}
                        _collect_dwarf_members(
                            record_die, expr_parser, 0, out_bytes, out_bits
                        )
                        sig = (
                            kind,
                            name,
                            byte_size,
                            tuple(sorted(out_bits.items())),
                        )
                        if sig in seen_sigs:
                            continue
                        seen_sigs.add(sig)
                        layouts.setdefault((kind, name), []).append(
                            DwarfLayout(
                                name=name,
                                kind=kind,
                                byte_size=byte_size,
                                members_byte_off=out_bytes,
                                members_bit_off=out_bits,
                            )
                        )
        except Exception:
            continue

    return layouts


def _check_struct_against_dwarf(
    st_row: dict[str, Any],
    fields: list[dict[str, Any]],
    candidates: list[DwarfLayout],
) -> tuple[str, str, list[int]]:
    """
    Compare a SQLite struct + fields against candidate DWARF layouts.
    Returns (status: 'pass'|'mismatch', details, verified_field_ids).
    """
    ast_size = st_row["size_bytes"]
    best_mismatch: str | None = None

    for cand in candidates:
        if ast_size is not None and int(ast_size) != cand.byte_size:
            best_mismatch = (
                f"size mismatch: AST={ast_size}B vs DWARF={cand.byte_size}B"
            )
            continue

        mismatches: list[str] = []
        verified_field_ids: list[int] = []
        for fld in fields:
            fname = fld["name"]
            if fname.startswith("<anon"):
                continue
            ast_bits = fld["offset_bits"]
            if ast_bits is None:
                continue
            dwarf_bits = cand.members_bit_off.get(fname)
            if dwarf_bits is None:
                continue
            if int(ast_bits) == dwarf_bits:
                verified_field_ids.append(int(fld["id"]))
            else:
                mismatches.append(
                    f"field '{fname}' offset AST={ast_bits}b vs DWARF={dwarf_bits}b"
                )

        if not mismatches:
            return (
                "pass",
                f"DWARF layout verified: size={cand.byte_size}B, {len(verified_field_ids)} fields matched",
                verified_field_ids,
            )
        best_mismatch = "; ".join(mismatches[:5])

    return ("mismatch", best_mismatch or "DWARF mismatch", [])


def verify_btf(
    db: Database,
    btf_path: str | Path,
    snapshot_id: int,
) -> dict[str, int]:
    """Optional cross-check against bpftool BTF JSON dump."""
    if not shutil.which("bpftool"):
        return {"checked": 0, "pass": 0, "mismatch": 0, "skipped": 1}
    p = Path(btf_path)
    if not p.exists():
        return {"checked": 0, "pass": 0, "mismatch": 0, "skipped": 1}

    raw = subprocess.check_output(
        ["bpftool", "btf", "dump", "file", str(p), "format", "json"],
        text=True,
        timeout=60,
    )
    btf_data = json.loads(raw)
    btf_types = btf_data.get("types", [])
    btf_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for t in btf_types:
        kind = t.get("kind")
        if kind in ("STRUCT", "UNION") and t.get("name"):
            k = "union" if kind == "UNION" else "struct"
            btf_by_key[(k, t["name"])] = t

    structs = db.conn.execute(
        """
        SELECT * FROM structs
        WHERE snapshot_id = ? AND is_anonymous = 0 AND size_bytes IS NOT NULL
        """,
        (snapshot_id,),
    ).fetchall()

    now = utc_now_iso()
    passed = 0
    mismatched = 0
    with db.conn:
        for st in structs:
            bt = btf_by_key.get((st["kind"], st["name"]))
            if not bt:
                continue
            btf_size = int(bt.get("size", -1))
            if int(st["size_bytes"]) == btf_size:
                status = "pass"
                details = f"BTF size={btf_size}B matched"
                passed += 1
            else:
                status = "mismatch"
                details = f"BTF size mismatch: AST={st['size_bytes']}B vs BTF={btf_size}B"
                mismatched += 1
            db.conn.execute(
                """
                INSERT INTO verification_results (
                    snapshot_id, target_type, target_id, check_kind, status, details, checked_at
                ) VALUES (?, 'struct', ?, 'btf_layout', ?, ?, ?)
                """,
                (snapshot_id, st["id"], status, details, now),
            )
    return {"checked": passed + mismatched, "pass": passed, "mismatch": mismatched, "skipped": 0}


def verify_source_roundtrip(
    db: Database,
    repo_root: Path,
    snapshot_id: int,
    sample_limit: int = 500,
) -> dict[str, int]:
    """Verify stored source slices match files on disk at recorded line ranges."""
    file_cache: dict[str, list[str]] = {}

    def _read_lines(rel: str) -> list[str] | None:
        if rel in file_cache:
            return file_cache[rel]
        p = (repo_root / rel) if not Path(rel).is_absolute() else Path(rel)
        if not p.is_file():
            return None
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        file_cache[rel] = lines
        return lines

    structs = db.conn.execute(
        """
        SELECT id, name, defining_file, defining_line, end_line, source_code
        FROM structs
        WHERE snapshot_id = ? AND is_anonymous = 0 AND source_code != ''
        LIMIT ?
        """,
        (snapshot_id, sample_limit),
    ).fetchall()

    functions = db.conn.execute(
        """
        SELECT id, name, def_file, def_line, def_end_line, source_code
        FROM functions
        WHERE snapshot_id = ? AND source_code != '' AND def_file != ''
        LIMIT ?
        """,
        (snapshot_id, sample_limit),
    ).fetchall()

    now = utc_now_iso()
    passed = 0
    mismatched = 0
    skipped = 0

    with db.conn:
        for st in structs:
            lines = _read_lines(st["defining_file"])
            if lines is None or not st["defining_line"] or not st["end_line"]:
                skipped += 1
                continue
            start = max(0, int(st["defining_line"]) - 1)
            end = min(len(lines), int(st["end_line"]))
            disk_chunk = "\n".join(lines[start:end])
            if st["source_code"].strip() in disk_chunk:
                status = "pass"
                details = f"Verified exact source slice in {st['defining_file']}:{st['defining_line']}-{st['end_line']}"
                passed += 1
            else:
                status = "mismatch"
                details = f"Source slice mismatch in {st['defining_file']}:{st['defining_line']}-{st['end_line']}"
                mismatched += 1
            db.conn.execute(
                """
                INSERT INTO verification_results (
                    snapshot_id, target_type, target_id, check_kind, status, details, checked_at
                ) VALUES (?, 'struct', ?, 'source_roundtrip', ?, ?, ?)
                """,
                (snapshot_id, st["id"], status, details, now),
            )

        for fn in functions:
            lines = _read_lines(fn["def_file"])
            if lines is None or not fn["def_line"] or not fn["def_end_line"]:
                skipped += 1
                continue
            start = max(0, int(fn["def_line"]) - 1)
            end = min(len(lines), int(fn["def_end_line"]))
            disk_chunk = "\n".join(lines[start:end])
            if fn["source_code"].strip() in disk_chunk:
                status = "pass"
                details = f"Verified exact function source in {fn['def_file']}:{fn['def_line']}-{fn['def_end_line']}"
                passed += 1
            else:
                status = "mismatch"
                details = f"Function source mismatch in {fn['def_file']}:{fn['def_line']}-{fn['def_end_line']}"
                mismatched += 1
            db.conn.execute(
                """
                INSERT INTO verification_results (
                    snapshot_id, target_type, target_id, check_kind, status, details, checked_at
                ) VALUES (?, 'function', ?, 'source_roundtrip', ?, ?, ?)
                """,
                (snapshot_id, fn["id"], status, details, now),
            )

    return {"pass": passed, "mismatch": mismatched, "skipped": skipped}


def verify_snapshot(
    db_path: str | Path,
    repo_root: str | Path,
    obj_dirs: list[str | Path] | None = None,
    btf_path: str | Path | None = None,
    roundtrip_limit: int = 500,
) -> dict[str, Any]:
    """Run independent verification checks against a snapshot DB."""
    root = Path(repo_root).resolve()
    db = Database(db_path)
    try:
        snap = db.get_latest_snapshot()
        if not snap:
            raise ValueError("Database has no snapshots to verify.")
        sid = int(snap["id"])
        now = utc_now_iso()

        # Clear previous verification results for clean re-verification
        with db.conn:
            db.conn.execute(
                "DELETE FROM verification_results WHERE snapshot_id = ?", (sid,)
            )
            db.conn.execute(
                "UPDATE structs SET verification_status = 'unverified' WHERE snapshot_id = ?",
                (sid,),
            )

        dwarf_summary = {"checked": 0, "pass": 0, "mismatch": 0, "dwarf_types_found": 0}
        if obj_dirs:
            dwarf_layouts = extract_dwarf_layouts(obj_dirs)
            dwarf_summary["dwarf_types_found"] = len(dwarf_layouts)

            structs = db.conn.execute(
                """
                SELECT * FROM structs
                WHERE snapshot_id = ? AND is_anonymous = 0 AND size_bytes IS NOT NULL
                """,
                (sid,),
            ).fetchall()

            with db.conn:
                for st in structs:
                    candidates = dwarf_layouts.get((st["kind"], st["name"]))
                    if not candidates:
                        continue
                    fields = [
                        dict(r)
                        for r in db.conn.execute(
                            "SELECT * FROM fields WHERE struct_id = ?", (st["id"],)
                        ).fetchall()
                    ]
                    status, details, verified_field_ids = _check_struct_against_dwarf(
                        dict(st), fields, candidates
                    )
                    dwarf_summary["checked"] += 1
                    if status == "pass":
                        dwarf_summary["pass"] += 1
                        db.conn.execute(
                            "UPDATE structs SET verification_status = 'verified' WHERE id = ?",
                            (st["id"],),
                        )
                        if verified_field_ids:
                            ph = ",".join("?" for _ in verified_field_ids)
                            db.conn.execute(
                                f"""
                                UPDATE struct_edges
                                SET confidence = 'verified'
                                WHERE from_struct_id = ?
                                  AND source = 'clang_ast'
                                  AND from_field_id IN ({ph})
                                """,
                                (st["id"], *verified_field_ids),
                            )
                    else:
                        dwarf_summary["mismatch"] += 1
                        db.conn.execute(
                            "UPDATE structs SET verification_status = 'mismatch' WHERE id = ?",
                            (st["id"],),
                        )

                    db.conn.execute(
                        """
                        INSERT INTO verification_results (
                            snapshot_id, target_type, target_id, check_kind, status, details, checked_at
                        ) VALUES (?, 'struct', ?, 'dwarf_layout', ?, ?, ?)
                        """,
                        (sid, st["id"], status, details, now),
                    )

        btf_summary = (
            verify_btf(db, btf_path, sid)
            if btf_path
            else {"checked": 0, "pass": 0, "mismatch": 0, "skipped": 1}
        )
        roundtrip_summary = verify_source_roundtrip(
            db, root, sid, sample_limit=roundtrip_limit
        )
        meta = db.get_meta(sid)
        return {
            "snapshot_id": sid,
            "dwarf": dwarf_summary,
            "btf": btf_summary,
            "roundtrip": roundtrip_summary,
            "verification_coverage": meta["verification"],
        }
    finally:
        db.close()
