"""Canonical SQLite repository layer for C/Linux Struct Documenter."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import yaml

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

DEFAULT_BOUNDARY_STRUCTS = (
    "list_head",
    "hlist_head",
    "hlist_node",
    "rb_node",
    "rb_root",
    "rb_root_cached",
    "spinlock_t",
    "raw_spinlock_t",
    "atomic_t",
    "atomic64_t",
    "atomic_long_t",
    "refcount_t",
    "mutex",
    "rw_semaphore",
    "seqlock_t",
    "seqcount_t",
    "rcu_head",
    "callback_head",
    "wait_queue_head_t",
    "completion",
    "work_struct",
    "timer_list",
    "kref",
    "lock_class_key",
)

PLUMBING_STRUCTS = (
    "spinlock",
    "spinlock_t",
    "raw_spinlock",
    "raw_spinlock_t",
    "arch_spinlock_t",
    "qspinlock",
    "atomic_t",
    "atomic64_t",
    "atomic_long_t",
    "refcount_t",
    "rcuref_t",
    "mutex",
    "rw_semaphore",
    "seqlock_t",
    "seqcount",
    "seqcount_t",
    "seqcount_spinlock_t",
    "seqcount_raw_spinlock_t",
    "percpu_counter",
    "rcu_head",
    "callback_head",
    "llist_node",
    "llist_head",
    "rcuwait",
    "wait_queue_head",
    "wait_queue_head_t",
    "swait_queue_head",
    "completion",
    "work_struct",
    "timer_list",
    "kref",
    "lock_class_key",
    "lockref",
    "kuid_t",
    "kgid_t",
    "timespec64",
    "file_ref_t",
    "freeptr_t",
    "mm_flags_t",
    "vma_flags_t",
    "pgd_t",
    "maple_tree",
    "xarray",
    "idr",
)

CONFIDENCE_RANK = {"heuristic": 1, "exact": 2, "verified": 3}
VISIBILITY_RANK = {
    "public_api": 0,
    "inline_helper": 1,
    "subsystem_header": 2,
    "c_static": 3,
}

_HEADER_FAMILIES = (
    {
        "fs.h",
        "dcache.h",
        "mount.h",
        "path.h",
        "super_types.h",
        "namei.h",
        "file.h",
        "filelock.h",
        "fs_struct.h",
        "fs_context.h",
    },
    {
        "mm.h",
        "mm_types.h",
        "vma.h",
        "mmap_lock.h",
        "page_ref.h",
        "pagemap.h",
        "gfp.h",
        "slab.h",
        "rmap.h",
        "swap.h",
        "mm_inline.h",
    },
    {
        "nsproxy.h",
        "sched.h",
        "pid.h",
        "pid_namespace.h",
        "mnt_namespace.h",
        "user_namespace.h",
        "ipc_namespace.h",
    },
)


def _is_core_header_match(
    struct_file: str, fn_decl_file: str, fn_def_file: str
) -> bool:
    if not struct_file:
        return False
    cand_files = [f for f in (fn_decl_file, fn_def_file) if f]
    if not cand_files:
        return False
    if struct_file in cand_files:
        return True

    st_base = Path(struct_file).name
    st_stem = st_base.replace("_types.h", ".h").removesuffix(".h")
    st_dir = Path(struct_file).parent.as_posix()

    for cf in cand_files:
        cf_base = Path(cf).name
        if cf_base == st_base:
            return True
        if cf.endswith("include/linux/sched/mm.h") and st_base in ("mm.h", "mm_types.h"):
            return True
        if st_stem and cf_base.removesuffix(".h").startswith(st_stem):
            return True
        if not struct_file.startswith("include/") and Path(cf).parent.as_posix() == st_dir:
            return True
        for fam in _HEADER_FAMILIES:
            if st_base in fam and cf_base in fam:
                return True
    return False


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_struct_name(raw_name: str) -> str:
    name = raw_name.strip()
    for prefix in ("struct ", "union "):
        if name.startswith(prefix):
            return name[len(prefix) :].strip()
    return name


def _sanitize_fts_query(query: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9_]+", query)
    if not tokens:
        return ""
    return " AND ".join(f'"{tok}"*' for tok in tokens)


class Database:
    """Canonical SQLite database access and overlay manager."""

    def __init__(self, db_path: str | Path, read_only: bool = False) -> None:
        self.db_path = Path(db_path)
        self.read_only = read_only
        if read_only:
            resolved = self.db_path.resolve()
            if not resolved.is_file():
                raise FileNotFoundError(f"SQLite database not found: {resolved}")
            uri = f"file:{quote(resolved.as_posix(), safe='/:')}?mode=ro&immutable=1"
            self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA journal_mode = WAL;")
            self._conn.execute("PRAGMA synchronous = NORMAL;")

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def init_schema(self) -> None:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        self._conn.executescript(sql)
        self._conn.commit()

    def clear_all(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM verification_results")
            self._conn.execute("DELETE FROM syscall_struct_links")
            self._conn.execute("DELETE FROM syscalls")
            self._conn.execute("DELETE FROM struct_edges")
            self._conn.execute("DELETE FROM function_struct_links")
            self._conn.execute("DELETE FROM fields")
            self._conn.execute("DELETE FROM functions")
            self._conn.execute("DELETE FROM structs")
            self._conn.execute("DELETE FROM snapshots")
            self._conn.execute("DELETE FROM structs_fts")
            self._conn.execute("DELETE FROM functions_fts")

    def create_snapshot(
        self,
        repo_name: str,
        repo_commit: str = "",
        config_hash: str = "",
        arch: str = "",
        compiler_version: str = "",
        scope: dict[str, Any] | None = None,
    ) -> int:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO snapshots (
                    repo_name, repo_commit, config_hash, arch,
                    compiler_version, scope_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    repo_name,
                    repo_commit,
                    config_hash,
                    arch,
                    compiler_version,
                    json.dumps(scope or {}),
                    utc_now_iso(),
                ),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def get_latest_snapshot(self) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM snapshots ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["scope"] = json.loads(d.get("scope_json") or "{}")
        except json.JSONDecodeError:
            d["scope"] = {}
        return d

    def _resolve_snapshot_id(self, snapshot_id: int | None) -> int | None:
        if snapshot_id is not None:
            return snapshot_id
        snap = self.get_latest_snapshot()
        return snap["id"] if snap else None

    def rebuild_fts(self, snapshot_id: int | None = None) -> None:
        sid = self._resolve_snapshot_id(snapshot_id)
        with self._conn:
            self._conn.execute("DELETE FROM structs_fts")
            self._conn.execute("DELETE FROM functions_fts")
            if sid is None:
                return
            self._conn.execute(
                """
                INSERT INTO structs_fts (struct_id, name, defining_file, raw_comment, notes)
                SELECT id, name, defining_file, raw_comment, notes
                FROM structs
                WHERE snapshot_id = ?
                """,
                (sid,),
            )
            self._conn.execute(
                """
                INSERT INTO functions_fts (function_id, name, signature, decl_comment, def_comment)
                SELECT id, name, signature, decl_comment, def_comment
                FROM functions
                WHERE snapshot_id = ?
                """,
                (sid,),
            )

    def get_meta(self, snapshot_id: int | None = None) -> dict[str, Any]:
        snap = (
            dict(
                self._conn.execute(
                    "SELECT * FROM snapshots WHERE id = ?", (snapshot_id,)
                ).fetchone()
                or {}
            )
            if snapshot_id is not None
            else self.get_latest_snapshot()
        )
        if not snap:
            return {
                "snapshot": None,
                "counts": {},
                "verification": {},
            }
        sid = snap["id"]
        counts = {
            "structs": self._scalar(
                "SELECT COUNT(*) FROM structs WHERE snapshot_id = ? AND is_anonymous = 0",
                (sid,),
            ),
            "total_records": self._scalar(
                "SELECT COUNT(*) FROM structs WHERE snapshot_id = ?", (sid,)
            ),
            "fields": self._scalar(
                """
                SELECT COUNT(*) FROM fields f
                JOIN structs s ON s.id = f.struct_id
                WHERE s.snapshot_id = ?
                """,
                (sid,),
            ),
            "functions": self._scalar(
                "SELECT COUNT(*) FROM functions WHERE snapshot_id = ?", (sid,)
            ),
            "struct_edges": self._scalar(
                """
                SELECT COUNT(*) FROM struct_edges e
                JOIN structs s ON s.id = e.from_struct_id
                WHERE s.snapshot_id = ?
                """,
                (sid,),
            ),
            "function_links": self._scalar(
                """
                SELECT COUNT(*) FROM function_struct_links l
                JOIN structs s ON s.id = l.struct_id
                WHERE s.snapshot_id = ?
                """,
                (sid,),
            ),
            "syscalls": self._scalar(
                "SELECT COUNT(*) FROM syscalls WHERE snapshot_id = ?", (sid,)
            ),
        }

        ver_rows = self._conn.execute(
            """
            SELECT verification_status, COUNT(*) AS cnt
            FROM structs
            WHERE snapshot_id = ? AND is_anonymous = 0
            GROUP BY verification_status
            """,
            (sid,),
        ).fetchall()
        struct_ver = {"verified": 0, "unverified": 0, "mismatch": 0}
        for r in ver_rows:
            struct_ver[r["verification_status"]] = r["cnt"]

        edge_conf_rows = self._conn.execute(
            """
            SELECT e.confidence, COUNT(*) AS cnt
            FROM struct_edges e
            JOIN structs s ON s.id = e.from_struct_id
            WHERE s.snapshot_id = ?
            GROUP BY e.confidence
            """,
            (sid,),
        ).fetchall()
        edge_conf = {"verified": 0, "exact": 0, "heuristic": 0}
        for r in edge_conf_rows:
            edge_conf[r["confidence"]] = r["cnt"]

        total_structs = counts["structs"] or 0
        total_edges = counts["struct_edges"] or 0
        verified_or_exact_edges = edge_conf["verified"] + edge_conf["exact"]
        checked_structs = struct_ver["verified"] + struct_ver["mismatch"]
        checked_pass_pct = (
            round(100.0 * struct_ver["verified"] / checked_structs, 1)
            if checked_structs
            else 0.0
        )

        vis_rows = self._conn.execute(
            """
            SELECT visibility, COUNT(*) AS cnt
            FROM functions
            WHERE snapshot_id = ?
            GROUP BY visibility
            """,
            (sid,),
        ).fetchall()
        vis_counts = {
            "public_api": 0,
            "inline_helper": 0,
            "subsystem_header": 0,
            "c_static": 0,
        }
        for r in vis_rows:
            vis_counts[r["visibility"]] = int(r["cnt"])

        return {
            "snapshot": snap,
            "counts": counts,
            "verification": {
                "structs": struct_ver,
                "checked_structs": checked_structs,
                "checked_pass_pct": checked_pass_pct,
                "edges_by_confidence": edge_conf,
                "struct_verified_pct": round(
                    100.0 * struct_ver["verified"] / total_structs, 1
                )
                if total_structs
                else 0.0,
                "edge_exact_or_verified_pct": round(
                    100.0 * verified_or_exact_edges / total_edges, 1
                )
                if total_edges
                else 0.0,
            },
            "function_visibility_counts": vis_counts,
            "default_boundaries": list(DEFAULT_BOUNDARY_STRUCTS),
            "plumbing_structs": list(PLUMBING_STRUCTS),
        }

    def _scalar(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        row = self._conn.execute(sql, params).fetchone()
        return int(row[0]) if row else 0

    def search(
        self, query: str, limit: int = 30, snapshot_id: int | None = None
    ) -> dict[str, list[dict[str, Any]]]:
        sid = self._resolve_snapshot_id(snapshot_id)
        if sid is None or not query.strip():
            return {"structs": [], "functions": []}

        fts_query = _sanitize_fts_query(query)
        structs_out: list[dict[str, Any]] = []
        funcs_out: list[dict[str, Any]] = []

        if fts_query:
            try:
                rows = self._conn.execute(
                    """
                    SELECT s.id, s.name, s.kind, s.defining_file, s.defining_line,
                           s.size_bytes, s.verification_status, s.raw_comment
                    FROM structs_fts f
                    JOIN structs s ON s.id = f.struct_id
                    WHERE structs_fts MATCH ? AND s.snapshot_id = ? AND s.is_anonymous = 0
                    ORDER BY
                        CASE WHEN lower(s.name) = lower(?) THEN 0 ELSE 1 END,
                        CASE WHEN s.defining_file LIKE 'include/%' THEN 0 ELSE 1 END,
                        rank
                    LIMIT ?
                    """,
                    (fts_query, sid, _normalize_struct_name(query), limit),
                ).fetchall()
                structs_out = [dict(r) for r in rows]

                frows = self._conn.execute(
                    """
                    SELECT fn.id, fn.name, fn.return_type, fn.signature,
                           fn.decl_file, fn.def_file, fn.def_line, fn.is_static_inline
                    FROM functions_fts ff
                    JOIN functions fn ON fn.id = ff.function_id
                    WHERE functions_fts MATCH ? AND fn.snapshot_id = ?
                    ORDER BY
                        CASE WHEN lower(fn.name) = lower(?) THEN 0 ELSE 1 END,
                        rank
                    LIMIT ?
                    """,
                    (fts_query, sid, query.strip(), limit),
                ).fetchall()
                funcs_out = [dict(r) for r in frows]
            except sqlite3.OperationalError:
                structs_out = []
                funcs_out = []

        if not structs_out:
            like = f"%{_normalize_struct_name(query)}%"
            rows = self._conn.execute(
                """
                SELECT id, name, kind, defining_file, defining_line,
                       size_bytes, verification_status, raw_comment
                FROM structs
                WHERE snapshot_id = ? AND is_anonymous = 0 AND name LIKE ?
                ORDER BY
                    CASE WHEN lower(name) = lower(?) THEN 0 ELSE 1 END,
                    CASE WHEN defining_file LIKE 'include/%' THEN 0 ELSE 1 END,
                    name
                LIMIT ?
                """,
                (sid, like, _normalize_struct_name(query), limit),
            ).fetchall()
            structs_out = [dict(r) for r in rows]

        if not funcs_out:
            like = f"%{query.strip()}%"
            frows = self._conn.execute(
                """
                SELECT id, name, return_type, signature,
                       decl_file, def_file, def_line, is_static_inline
                FROM functions
                WHERE snapshot_id = ? AND name LIKE ?
                ORDER BY CASE WHEN lower(name) = lower(?) THEN 0 ELSE 1 END, name
                LIMIT ?
                """,
                (sid, like, query.strip(), limit),
            ).fetchall()
            funcs_out = [dict(r) for r in frows]

        sc_like = f"%{query.strip()}%"
        sc_rows = self._conn.execute(
            """
            SELECT id, name, signature, def_file, def_line, summary, doc_comment
            FROM syscalls
            WHERE snapshot_id = ? AND (name LIKE ? OR summary LIKE ?)
            ORDER BY CASE WHEN lower(name) = lower(?) THEN 0 ELSE 1 END, name
            LIMIT ?
            """,
            (sid, sc_like, sc_like, query.strip(), limit),
        ).fetchall()
        syscalls_out = [dict(r) for r in sc_rows]

        return {"structs": structs_out, "functions": funcs_out, "syscalls": syscalls_out}

    def resolve_seed_struct(
        self, seed: str | int, snapshot_id: int | None = None
    ) -> dict[str, Any] | None:
        sid = self._resolve_snapshot_id(snapshot_id)
        if sid is None:
            return None

        if isinstance(seed, int) or (isinstance(seed, str) and seed.strip().isdigit()):
            row = self._conn.execute(
                "SELECT * FROM structs WHERE id = ? AND snapshot_id = ?",
                (int(seed), sid),
            ).fetchone()
            return dict(row) if row else None

        name = _normalize_struct_name(str(seed))
        row = self._conn.execute(
            """
            SELECT s.*,
                   (SELECT COUNT(*) FROM fields f WHERE f.struct_id = s.id) AS field_count
            FROM structs s
            WHERE s.snapshot_id = ? AND s.name = ?
            ORDER BY
                s.is_anonymous ASC,
                CASE WHEN s.size_bytes IS NOT NULL THEN 0 ELSE 1 END,
                field_count DESC,
                CASE
                    WHEN s.defining_file LIKE 'include/linux/%' THEN 0
                    WHEN s.defining_file LIKE 'include/%' THEN 1
                    ELSE 2
                END,
                CASE s.verification_status WHEN 'verified' THEN 0 ELSE 1 END,
                s.id ASC
            LIMIT 1
            """,
            (sid, name),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d.pop("field_count", None)
        return d

    def get_subgraph(
        self,
        seed: str | int,
        depth: int = 1,
        boundary_names: list[str] | None = None,
        direction: str = "outgoing",
        max_nodes: int = 50,
        min_confidence: str = "all",
        hide_plumbing: bool = True,
        snapshot_id: int | None = None,
    ) -> dict[str, Any] | None:
        sid = self._resolve_snapshot_id(snapshot_id)
        if isinstance(seed, int):
            raw_seeds = [seed]
        else:
            raw_seeds = [s.strip() for s in str(seed).split(",") if s.strip()]

        seed_rows: list[dict[str, Any]] = []
        seen_seed_ids: set[int] = set()
        for raw_s in raw_seeds:
            row = self.resolve_seed_struct(raw_s, snapshot_id=sid)
            if row and row["id"] not in seen_seed_ids:
                seed_rows.append(row)
                seen_seed_ids.add(int(row["id"]))

        if not seed_rows:
            return None

        depth = max(0, min(int(depth), 4))
        max_nodes = max(1, min(int(max_nodes), 150))
        direction = direction if direction in ("outgoing", "incoming", "both") else "outgoing"
        min_rank = CONFIDENCE_RANK.get(min_confidence, 0)

        boundary_set = {
            _normalize_struct_name(b)
            for b in (
                boundary_names if boundary_names is not None else DEFAULT_BOUNDARY_STRUCTS
            )
            if b.strip()
        }
        plumbing_set = set(PLUMBING_STRUCTS) if hide_plumbing else set()

        visited_depth: dict[int, int] = {}
        struct_cache: dict[int, dict[str, Any]] = {}
        queue: deque[tuple[int, int]] = deque()
        for sr in seed_rows:
            sr_id = int(sr["id"])
            visited_depth[sr_id] = 0
            struct_cache[sr_id] = sr
            queue.append((sr_id, 0))
        truncated = False

        def _fetch_neighbors(node_id: int) -> list[tuple[int, int]]:
            rows: list[sqlite3.Row] = []
            if direction in ("outgoing", "both"):
                rows.extend(
                    self._conn.execute(
                        """
                        SELECT e.to_struct_id AS nbr_id, e.confidence,
                               s.name AS nbr_name, s.is_anonymous
                        FROM struct_edges e
                        JOIN structs s ON s.id = e.to_struct_id
                        WHERE e.from_struct_id = ?
                        ORDER BY
                            CASE e.confidence
                                WHEN 'verified' THEN 0
                                WHEN 'exact' THEN 1
                                ELSE 2
                            END,
                            s.is_anonymous ASC,
                            e.id ASC
                        """,
                        (node_id,),
                    ).fetchall()
                )
            if direction in ("incoming", "both"):
                rows.extend(
                    self._conn.execute(
                        """
                        SELECT e.from_struct_id AS nbr_id, e.confidence,
                               s.name AS nbr_name, s.is_anonymous
                        FROM struct_edges e
                        JOIN structs s ON s.id = e.from_struct_id
                        WHERE e.to_struct_id = ?
                        ORDER BY
                            CASE e.confidence
                                WHEN 'verified' THEN 0
                                WHEN 'exact' THEN 1
                                ELSE 2
                            END,
                            s.is_anonymous ASC,
                            e.id ASC
                        """,
                        (node_id,),
                    ).fetchall()
                )

            result: list[tuple[int, int]] = []
            seen: set[int] = set()
            for r in rows:
                if min_rank and CONFIDENCE_RANK.get(r["confidence"], 0) < min_rank:
                    continue
                nid = int(r["nbr_id"])
                if r["nbr_name"] in plumbing_set and nid not in seen_seed_ids:
                    continue
                if nid not in seen and nid != node_id:
                    seen.add(nid)
                    result.append((nid, 1 if r["nbr_name"] in boundary_set else 0))
            # Expand non-boundary neighbors before boundary ones if hitting max_nodes.
            result.sort(key=lambda item: item[1])
            return result

        while queue:
            curr_id, curr_d = queue.popleft()
            curr_struct = struct_cache[curr_id]
            is_boundary = curr_id not in seen_seed_ids and curr_struct["name"] in boundary_set
            if is_boundary or curr_d >= depth:
                continue

            for nbr_id, _ in _fetch_neighbors(curr_id):
                if nbr_id in visited_depth:
                    continue
                if len(visited_depth) >= max_nodes:
                    truncated = True
                    continue
                row = self._conn.execute(
                    "SELECT * FROM structs WHERE id = ?", (nbr_id,)
                ).fetchone()
                if not row:
                    continue
                struct_cache[nbr_id] = dict(row)
                visited_depth[nbr_id] = curr_d + 1
                if curr_d + 1 < depth and struct_cache[nbr_id]["name"] not in boundary_set:
                    queue.append((nbr_id, curr_d + 1))

        node_ids = list(visited_depth.keys())
        placeholders = ",".join("?" for _ in node_ids)

        # Fetch all edges strictly between included nodes
        edge_rows = self._conn.execute(
            f"""
            SELECT e.*, f.name AS from_field_name, f.dot_path AS from_field_dot_path
            FROM struct_edges e
            LEFT JOIN fields f ON f.id = e.from_field_id
            WHERE e.from_struct_id IN ({placeholders})
              AND e.to_struct_id IN ({placeholders})
            ORDER BY e.id ASC
            """,
            (*node_ids, *node_ids),
        ).fetchall()

        edges: list[dict[str, Any]] = []
        for r in edge_rows:
            if min_rank and CONFIDENCE_RANK.get(r["confidence"], 0) < min_rank:
                continue
            edges.append(dict(r))

        # Fetch fields for all nodes
        fields_by_struct: dict[int, list[dict[str, Any]]] = {nid: [] for nid in node_ids}
        field_rows = self._conn.execute(
            f"""
            SELECT f.*, ts.name AS target_struct_name
            FROM fields f
            LEFT JOIN structs ts ON ts.id = f.target_struct_id
            WHERE f.struct_id IN ({placeholders})
            ORDER BY f.struct_id ASC, f.field_order ASC, f.id ASC
            """,
            tuple(node_ids),
        ).fetchall()
        for fr in field_rows:
            fields_by_struct[fr["struct_id"]].append(dict(fr))

        # Fetch function counts by role per node
        fn_counts_by_struct: dict[int, dict[str, int]] = {nid: {} for nid in node_ids}
        fn_rows = self._conn.execute(
            f"""
            SELECT struct_id, role, COUNT(DISTINCT function_id) AS cnt
            FROM function_struct_links
            WHERE struct_id IN ({placeholders})
            GROUP BY struct_id, role
            """,
            tuple(node_ids),
        ).fetchall()
        for fr in fn_rows:
            fn_counts_by_struct[fr["struct_id"]][fr["role"]] = int(fr["cnt"])

        # Count total outgoing edges per node to show whether node has unexpanded links
        out_total_rows = self._conn.execute(
            f"""
            SELECT from_struct_id, COUNT(*) AS cnt
            FROM struct_edges
            WHERE from_struct_id IN ({placeholders})
            GROUP BY from_struct_id
            """,
            tuple(node_ids),
        ).fetchall()
        out_total_map = {r["from_struct_id"]: int(r["cnt"]) for r in out_total_rows}
        out_shown_map: dict[int, int] = {}
        for e in edges:
            out_shown_map[e["from_struct_id"]] = out_shown_map.get(e["from_struct_id"], 0) + 1

        nodes: list[dict[str, Any]] = []
        for nid in node_ids:
            st = dict(struct_cache[nid])
            is_boundary = nid not in seen_seed_ids and st["name"] in boundary_set
            unexpanded_count = max(0, out_total_map.get(nid, 0) - out_shown_map.get(nid, 0))
            st["is_seed"] = nid in seen_seed_ids
            st["is_boundary"] = is_boundary
            st["depth"] = visited_depth[nid]
            st["unexpanded_edge_count"] = unexpanded_count
            st["fields"] = fields_by_struct.get(nid, [])
            st["function_counts"] = fn_counts_by_struct.get(nid, {})
            # Omit heavy source_code from graph payload (loaded on demand in detail endpoint)
            st.pop("source_code", None)
            nodes.append(st)

        return {
            "seed": ",".join(sr["name"] for sr in seed_rows),
            "seed_id": int(seed_rows[0]["id"]),
            "seed_ids": [int(sr["id"]) for sr in seed_rows],
            "depth": depth,
            "direction": direction,
            "hide_plumbing": hide_plumbing,
            "truncated": truncated,
            "nodes": nodes,
            "edges": edges,
        }

    def get_struct_detail(self, struct_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM structs WHERE id = ?", (struct_id,)
        ).fetchone()
        if not row:
            return None
        struct_data = dict(row)

        fields = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT f.*, ts.name AS target_struct_name
                FROM fields f
                LEFT JOIN structs ts ON ts.id = f.target_struct_id
                WHERE f.struct_id = ?
                ORDER BY f.field_order ASC, f.id ASC
                """,
                (struct_id,),
            ).fetchall()
        ]

        verifications = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT * FROM verification_results
                WHERE target_type = 'struct' AND target_id = ?
                ORDER BY id DESC
                """,
                (struct_id,),
            ).fetchall()
        ]

        outgoing_edges = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT e.*, f.name AS from_field_name, ts.name AS to_struct_name
                FROM struct_edges e
                LEFT JOIN fields f ON f.id = e.from_field_id
                JOIN structs ts ON ts.id = e.to_struct_id
                WHERE e.from_struct_id = ?
                ORDER BY e.id ASC
                """,
                (struct_id,),
            ).fetchall()
        ]

        incoming_edges = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT e.*, f.name AS from_field_name, fs.name AS from_struct_name
                FROM struct_edges e
                LEFT JOIN fields f ON f.id = e.from_field_id
                JOIN structs fs ON fs.id = e.from_struct_id
                WHERE e.to_struct_id = ?
                ORDER BY e.id ASC
                """,
                (struct_id,),
            ).fetchall()
        ]

        fn_rows = self._conn.execute(
            """
            SELECT fn.id, fn.name, fn.return_type, fn.signature,
                   fn.decl_file, fn.decl_line, fn.def_file, fn.def_line,
                   fn.decl_comment, fn.def_comment, fn.is_static_inline,
                   fn.visibility, fn.source_origin,
                   (fn.source_code != '') AS has_source,
                   l.role, l.param_name, l.is_const, l.source, l.confidence
            FROM function_struct_links l
            JOIN functions fn ON fn.id = l.function_id
            WHERE l.struct_id = ?
            """,
            (struct_id,),
        ).fetchall()

        functions_by_role: dict[str, list[dict[str, Any]]] = {
            "returns": [],
            "initializes": [],
            "takes": [],
            "destroys": [],
            "out_param": [],
        }
        seen_fn_vis: dict[int, str] = {}
        struct_file = struct_data.get("defining_file") or ""
        for fr in fn_rows:
            item = dict(fr)
            item["has_source"] = bool(item.get("has_source"))
            item["is_core_header"] = _is_core_header_match(
                struct_file,
                item.get("decl_file") or "",
                item.get("def_file") or "",
            )
            seen_fn_vis[int(item["id"])] = item.get("visibility") or "c_static"
            role = item["role"]
            functions_by_role.setdefault(role, []).append(item)

        for role_list in functions_by_role.values():
            role_list.sort(
                key=lambda it: (
                    0 if it["is_core_header"] else 1,
                    VISIBILITY_RANK.get(it.get("visibility") or "c_static", 9),
                    0 if it["has_source"] else 1,
                    -CONFIDENCE_RANK.get(it.get("confidence") or "heuristic", 0),
                    it["name"].lower(),
                )
            )

        visibility_counts = {
            "public_api": 0,
            "inline_helper": 0,
            "subsystem_header": 0,
            "c_static": 0,
        }
        for vis in seen_fn_vis.values():
            visibility_counts[vis] = visibility_counts.get(vis, 0) + 1

        syscalls = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT sc.id, sc.name, sc.signature, sc.def_file, sc.def_line,
                       sc.summary, sc.doc_comment,
                       l.reason, l.source, l.confidence
                FROM syscall_struct_links l
                JOIN syscalls sc ON sc.id = l.syscall_id
                WHERE l.struct_id = ?
                ORDER BY
                    CASE l.source
                        WHEN 'manual' THEN 0
                        WHEN 'body_ref' THEN 1
                        ELSE 2
                    END,
                    sc.name ASC
                """,
                (struct_id,),
            ).fetchall()
        ]

        return {
            "struct": struct_data,
            "fields": fields,
            "verifications": verifications,
            "outgoing_edges": outgoing_edges,
            "incoming_edges": incoming_edges,
            "functions_by_role": functions_by_role,
            "visibility_counts": visibility_counts,
            "syscalls": syscalls,
        }

    def get_syscall_detail(self, syscall_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM syscalls WHERE id = ?", (syscall_id,)
        ).fetchone()
        if not row:
            return None
        sc_data = dict(row)
        linked_structs = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT s.id AS struct_id, s.name AS struct_name, s.kind,
                       s.defining_file, s.defining_line,
                       l.reason, l.source, l.confidence
                FROM syscall_struct_links l
                JOIN structs s ON s.id = l.struct_id
                WHERE l.syscall_id = ?
                ORDER BY
                    CASE l.source WHEN 'manual' THEN 0 WHEN 'body_ref' THEN 1 ELSE 2 END,
                    s.name ASC
                """,
                (syscall_id,),
            ).fetchall()
        ]
        return {
            "syscall": sc_data,
            "linked_structs": linked_structs,
        }

    def get_function_detail(self, function_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM functions WHERE id = ?", (function_id,)
        ).fetchone()
        if not row:
            return None
        fn_data = dict(row)
        linked_structs = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT s.id AS struct_id, s.name AS struct_name, s.kind,
                       s.defining_file, s.defining_line,
                       l.role, l.param_name, l.is_const, l.source, l.confidence
                FROM function_struct_links l
                JOIN structs s ON s.id = l.struct_id
                WHERE l.function_id = ?
                ORDER BY l.role ASC, s.name ASC
                """,
                (function_id,),
            ).fetchall()
        ]
        return {
            "function": fn_data,
            "linked_structs": linked_structs,
        }

    def apply_overlay_file(
        self, overlay_path: str | Path, snapshot_id: int | None = None
    ) -> dict[str, int]:
        path = Path(overlay_path)
        if not path.exists():
            return {"edges_applied": 0, "notes_applied": 0, "skipped": 0}

        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        sid = self._resolve_snapshot_id(snapshot_id)
        if sid is None:
            return {"edges_applied": 0, "notes_applied": 0, "skipped": 0}

        edges_applied = 0
        notes_applied = 0
        skipped = 0

        for edge in data.get("edges") or []:
            applied = self._apply_single_overlay_edge(edge, sid)
            if applied is not None:
                edges_applied += 1
            else:
                skipped += 1

        notes = data.get("notes") or {}
        if notes:
            with self._conn:
                for struct_name, note_text in notes.items():
                    target = self.resolve_seed_struct(struct_name, snapshot_id=sid)
                    if target:
                        self._conn.execute(
                            "UPDATE structs SET notes = ? WHERE id = ?",
                            (str(note_text).strip(), target["id"]),
                        )
                        notes_applied += 1
                    else:
                        skipped += 1
            if notes_applied:
                self.rebuild_fts(sid)

        return {
            "edges_applied": edges_applied,
            "notes_applied": notes_applied,
            "skipped": skipped,
        }

    def _apply_single_overlay_edge(
        self, edge: dict[str, Any], snapshot_id: int
    ) -> dict[str, Any] | None:
        from_name = str(edge.get("from_struct") or "").strip()
        to_name = str(edge.get("to_struct") or "").strip()
        from_field_name = str(edge.get("from_field") or "").strip()
        kind = str(edge.get("kind") or "manual").strip()
        if kind not in ("embedded", "pointer", "array", "list_head", "rb_node", "manual"):
            kind = "manual"
        label = str(edge.get("label") or "").strip()
        confidence = str(edge.get("confidence") or "verified").strip()
        if confidence not in ("exact", "heuristic", "verified"):
            confidence = "verified"

        if not from_name or not to_name:
            return None

        from_struct = self.resolve_seed_struct(from_name, snapshot_id=snapshot_id)
        to_struct = self.resolve_seed_struct(to_name, snapshot_id=snapshot_id)
        if not from_struct or not to_struct:
            return None

        from_field_id: int | None = None
        if from_field_name:
            frow = self._conn.execute(
                """
                SELECT id FROM fields
                WHERE struct_id = ? AND (name = ? OR dot_path = ?)
                ORDER BY field_order ASC LIMIT 1
                """,
                (from_struct["id"], from_field_name, from_field_name),
            ).fetchone()
            if frow:
                from_field_id = int(frow["id"])

        with self._conn:
            existing = self._conn.execute(
                """
                SELECT id FROM struct_edges
                WHERE from_struct_id = ?
                  AND COALESCE(from_field_id, -1) = COALESCE(?, -1)
                  AND to_struct_id = ?
                  AND kind = ?
                  AND label = ?
                """,
                (from_struct["id"], from_field_id, to_struct["id"], kind, label),
            ).fetchone()
            if existing:
                self._conn.execute(
                    """
                    UPDATE struct_edges
                    SET source = 'manual', confidence = ?
                    WHERE id = ?
                    """,
                    (confidence, existing["id"]),
                )
                edge_id = int(existing["id"])
            else:
                cur = self._conn.execute(
                    """
                    INSERT INTO struct_edges (
                        from_struct_id, from_field_id, to_struct_id,
                        kind, label, source, confidence
                    ) VALUES (?, ?, ?, ?, ?, 'manual', ?)
                    """,
                    (
                        from_struct["id"],
                        from_field_id,
                        to_struct["id"],
                        kind,
                        label,
                        confidence,
                    ),
                )
                assert cur.lastrowid is not None
                edge_id = int(cur.lastrowid)

        row = self._conn.execute(
            """
            SELECT e.*, f.name AS from_field_name
            FROM struct_edges e
            LEFT JOIN fields f ON f.id = e.from_field_id
            WHERE e.id = ?
            """,
            (edge_id,),
        ).fetchone()
        return dict(row) if row else None

    def upsert_overlay_entry(
        self,
        overlay_path: str | Path,
        entry: dict[str, Any],
        snapshot_id: int | None = None,
    ) -> dict[str, Any]:
        path = Path(overlay_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        else:
            data = {}
        edges_list: list[dict[str, Any]] = list(data.get("edges") or [])
        notes_dict: dict[str, str] = dict(data.get("notes") or {})

        sid = self._resolve_snapshot_id(snapshot_id)
        if sid is None:
            raise ValueError("No snapshot present in database.")

        result: dict[str, Any] = {}

        if "note" in entry and entry.get("struct_name"):
            sname = _normalize_struct_name(str(entry["struct_name"]))
            note_val = str(entry["note"]).strip()
            notes_dict[sname] = note_val
            target = self.resolve_seed_struct(sname, snapshot_id=sid)
            if not target:
                raise ValueError(f"Struct '{sname}' not found in database.")
            with self._conn:
                self._conn.execute(
                    "UPDATE structs SET notes = ? WHERE id = ?", (note_val, target["id"])
                )
            self.rebuild_fts(sid)
            result["note_updated"] = sname

        if entry.get("from_struct") and entry.get("to_struct"):
            edge_obj = {
                "from_struct": _normalize_struct_name(str(entry["from_struct"])),
                "from_field": str(entry.get("from_field") or "").strip(),
                "to_struct": _normalize_struct_name(str(entry["to_struct"])),
                "kind": str(entry.get("kind") or "manual").strip(),
                "label": str(entry.get("label") or "").strip(),
                "confidence": str(entry.get("confidence") or "verified").strip(),
            }
            applied = self._apply_single_overlay_edge(edge_obj, sid)
            if applied is None:
                raise ValueError(
                    f"Could not resolve structs '{edge_obj['from_struct']}' -> '{edge_obj['to_struct']}'."
                )
            replaced = False
            for idx, existing in enumerate(edges_list):
                if (
                    existing.get("from_struct") == edge_obj["from_struct"]
                    and str(existing.get("from_field") or "") == edge_obj["from_field"]
                    and existing.get("to_struct") == edge_obj["to_struct"]
                    and existing.get("kind") == edge_obj["kind"]
                ):
                    edges_list[idx] = edge_obj
                    replaced = True
                    break
            if not replaced:
                edges_list.append(edge_obj)
            result["edge"] = applied

        data["edges"] = edges_list
        data["notes"] = notes_dict
        path.write_text(
            yaml.safe_dump(data, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )
        return result

    def get_stats(self, snapshot_id: int | None = None) -> dict[str, Any]:
        meta = self.get_meta(snapshot_id)
        sid = meta["snapshot"]["id"] if meta.get("snapshot") else None
        if sid is None:
            return meta
        top_structs = [
            dict(r)
            for r in self._conn.execute(
                """
                SELECT s.id, s.name, s.defining_file, s.size_bytes, s.verification_status,
                       (SELECT COUNT(*) FROM fields f WHERE f.struct_id = s.id) AS field_count,
                       (SELECT COUNT(*) FROM struct_edges e WHERE e.from_struct_id = s.id) AS out_edges,
                       (SELECT COUNT(DISTINCT function_id) FROM function_struct_links l WHERE l.struct_id = s.id) AS fn_count
                FROM structs s
                WHERE s.snapshot_id = ? AND s.is_anonymous = 0
                ORDER BY fn_count DESC, out_edges DESC, field_count DESC
                LIMIT 20
                """,
                (sid,),
            ).fetchall()
        ]
        meta["top_structs"] = top_structs
        return meta
