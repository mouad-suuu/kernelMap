PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_name TEXT NOT NULL,
    repo_commit TEXT NOT NULL DEFAULT '',
    config_hash TEXT NOT NULL DEFAULT '',
    arch TEXT NOT NULL DEFAULT '',
    compiler_version TEXT NOT NULL DEFAULT '',
    scope_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS structs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    usr TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('struct', 'union')),
    defining_file TEXT NOT NULL,
    defining_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    size_bytes INTEGER,
    raw_comment TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    source_code TEXT NOT NULL DEFAULT '',
    is_anonymous INTEGER NOT NULL DEFAULT 0,
    verification_status TEXT NOT NULL DEFAULT 'unverified'
        CHECK(verification_status IN ('unverified', 'verified', 'mismatch')),
    UNIQUE(snapshot_id, usr)
);

CREATE TABLE IF NOT EXISTS fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    struct_id INTEGER NOT NULL REFERENCES structs(id) ON DELETE CASCADE,
    parent_field_id INTEGER REFERENCES fields(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    dot_path TEXT NOT NULL,
    type_spelling TEXT NOT NULL,
    canonical_type TEXT NOT NULL,
    target_struct_id INTEGER REFERENCES structs(id) ON DELETE SET NULL,
    edge_kind TEXT NOT NULL
        CHECK(edge_kind IN ('primitive', 'embedded', 'pointer', 'array', 'func_ptr', 'list_head', 'rb_node')),
    offset_bits INTEGER,
    size_bits INTEGER,
    is_const INTEGER NOT NULL DEFAULT 0,
    raw_comment TEXT NOT NULL DEFAULT '',
    field_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS functions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    usr TEXT NOT NULL,
    name TEXT NOT NULL,
    return_type TEXT NOT NULL,
    signature TEXT NOT NULL,
    decl_file TEXT NOT NULL DEFAULT '',
    decl_line INTEGER,
    def_file TEXT NOT NULL DEFAULT '',
    def_line INTEGER,
    def_end_line INTEGER,
    decl_comment TEXT NOT NULL DEFAULT '',
    def_comment TEXT NOT NULL DEFAULT '',
    source_code TEXT NOT NULL DEFAULT '',
    is_static_inline INTEGER NOT NULL DEFAULT 0,
    visibility TEXT NOT NULL DEFAULT 'c_static'
        CHECK(visibility IN ('public_api', 'inline_helper', 'subsystem_header', 'c_static')),
    source_origin TEXT NOT NULL DEFAULT 'clang_ast'
        CHECK(source_origin IN ('clang_ast', 'source_lookup')),
    UNIQUE(snapshot_id, usr)
);

CREATE TABLE IF NOT EXISTS function_struct_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    function_id INTEGER NOT NULL REFERENCES functions(id) ON DELETE CASCADE,
    struct_id INTEGER NOT NULL REFERENCES structs(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('returns', 'takes', 'out_param', 'initializes', 'destroys')),
    param_name TEXT NOT NULL DEFAULT '',
    is_const INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL CHECK(source IN ('clang_ast', 'heuristic', 'manual')),
    confidence TEXT NOT NULL CHECK(confidence IN ('exact', 'heuristic', 'verified')),
    UNIQUE(function_id, struct_id, role, param_name)
);

CREATE TABLE IF NOT EXISTS struct_edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_struct_id INTEGER NOT NULL REFERENCES structs(id) ON DELETE CASCADE,
    from_field_id INTEGER REFERENCES fields(id) ON DELETE SET NULL,
    to_struct_id INTEGER NOT NULL REFERENCES structs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('embedded', 'pointer', 'array', 'list_head', 'rb_node', 'manual')),
    label TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL CHECK(source IN ('clang_ast', 'heuristic', 'manual')),
    confidence TEXT NOT NULL CHECK(confidence IN ('exact', 'heuristic', 'verified'))
);

CREATE TABLE IF NOT EXISTS syscalls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    signature TEXT NOT NULL,
    def_file TEXT NOT NULL,
    def_line INTEGER NOT NULL,
    def_end_line INTEGER NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    doc_comment TEXT NOT NULL DEFAULT '',
    source_code TEXT NOT NULL DEFAULT '',
    UNIQUE(snapshot_id, name)
);

CREATE TABLE IF NOT EXISTS syscall_struct_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    syscall_id INTEGER NOT NULL REFERENCES syscalls(id) ON DELETE CASCADE,
    struct_id INTEGER NOT NULL REFERENCES structs(id) ON DELETE CASCADE,
    reason TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL CHECK(source IN ('body_ref', 'call_graph', 'manual')),
    confidence TEXT NOT NULL CHECK(confidence IN ('exact', 'heuristic', 'verified')),
    UNIQUE(syscall_id, struct_id)
);

CREATE TABLE IF NOT EXISTS verification_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL CHECK(target_type IN ('struct', 'function', 'edge', 'syscall')),
    target_id INTEGER NOT NULL,
    check_kind TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pass', 'mismatch', 'skipped')),
    details TEXT NOT NULL DEFAULT '',
    checked_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS structs_fts USING fts5(
    struct_id UNINDEXED,
    name,
    defining_file,
    raw_comment,
    notes
);

CREATE VIRTUAL TABLE IF NOT EXISTS functions_fts USING fts5(
    function_id UNINDEXED,
    name,
    signature,
    decl_comment,
    def_comment
);

CREATE INDEX IF NOT EXISTS idx_structs_name ON structs(name);
CREATE INDEX IF NOT EXISTS idx_structs_snapshot_name ON structs(snapshot_id, name);
CREATE INDEX IF NOT EXISTS idx_fields_struct_id ON fields(struct_id);
CREATE INDEX IF NOT EXISTS idx_fields_target_struct_id ON fields(target_struct_id);
CREATE INDEX IF NOT EXISTS idx_struct_edges_from ON struct_edges(from_struct_id);
CREATE INDEX IF NOT EXISTS idx_struct_edges_to ON struct_edges(to_struct_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_struct_edges_unique
    ON struct_edges(from_struct_id, COALESCE(from_field_id, -1), to_struct_id, kind, label);
CREATE INDEX IF NOT EXISTS idx_fn_links_struct_role ON function_struct_links(struct_id, role);
CREATE INDEX IF NOT EXISTS idx_fn_links_function ON function_struct_links(function_id);
CREATE INDEX IF NOT EXISTS idx_functions_visibility ON functions(snapshot_id, visibility);
CREATE INDEX IF NOT EXISTS idx_syscalls_name ON syscalls(snapshot_id, name);
CREATE INDEX IF NOT EXISTS idx_syscall_links_struct ON syscall_struct_links(struct_id);
CREATE INDEX IF NOT EXISTS idx_verif_target ON verification_results(snapshot_id, target_type, target_id);
