# PROJECT MAP

## Purpose

A struct-centric C codebase explorer, documentation database, and verifier. Maps C structs as interactive SQL-style linked tables paired with defining headers, comments, full source slices, lifecycle functions (`returns`, `initializes`, `takes`, `destroys`), semantic overlays (`container_of` / `list_head`), and independent DWARF/BTF/source verification. Designed generically for any C codebase with `compile_commands.json`, with optional Linux kernel adapters.

## Git / Change Safety

- Active development happens on feature branches (`feature/*`, `fix/*`), never directly on `main` or `master`.
- Never commit `repos/`, `.venv/`, `node_modules/`, or generated `.db` files.

## Stack

- **Indexer**: Python 3 + Clang (`clang.cindex` backed by system `libclang-21`)
- **Storage**: SQLite (WAL mode + FTS5) + YAML semantic overlays (`overlays/*.yaml`)
- **Verifier**: Python + `pyelftools` (DWARF) + optional `bpftool` (BTF) + source round-trip checks
- **API**: FastAPI + Pydantic + Uvicorn
- **Frontend**: React + TypeScript + Vite + `@xyflow/react` + `elkjs` + `lucide-react` (no emojis in UI)

## Directory Structure

```text
documenter/
├── README.md                   # Project overview, quickstart, CLI & REST API reference
├── PROJECT_MAP.md              # Architectural source of truth
├── vercel.json                 # Vercel build, SPA/API rewrites & serverless includeFiles
├── requirements.txt            # Minimal root Python deps for Vercel serverless runtime
├── api/
│   └── index.py                # Vercel read-only FastAPI ASGI entrypoint (+ KERNELMAP_DB_URL fallback)
├── Dockerfile                  # Multi-stage Node + slim Python read-only web container
├── .dockerignore
├── docs/
│   ├── logo.png                # kernelMap penguin mascot logo
│   └── screenshot.png          # UI screenshot for README
├── backend/
│   ├── requirements.txt        # Full indexer + verifier + server dependencies
│   ├── requirements-web.txt    # Slim runtime dependencies for serving prebuilt DBs
│   └── documenter/
│       ├── __init__.py
│       ├── schema.sql          # Canonical SQLite DDL + FTS5 tables
│       ├── db.py               # Canonical DB repository, immutable read-only URI mode, BFS & overlay sync
│       ├── indexer.py          # Parallel Clang AST indexer + header-first API & noise filter
│       ├── source_resolver.py  # Pass 2 .c body & comment resolver for uncompiled header APIs
│       ├── syscalls.py         # SYSCALL_DEFINE extractor (mm/fs/kernel/ipc/net/security/block/io_uring)
│       ├── verifier.py         # DWARF (struct + typedef), BTF & source round-trip verifier
│       ├── api.py              # Thin FastAPI REST layer (/api/v1/*) + static serving (--read-only)
│       └── cli.py              # Unified CLI (index, verify, serve, stats, enrich-syscalls)
├── overlays/
│   └── linux-core.yaml         # Curated intrusive container links, notes & syscalls (keyed by struct/field names)
├── scripts/
│   ├── setup_linux.sh          # Shallow Linux clone + scoped mm/fs build + compile_commands
│   ├── vercel_build.sh         # Vercel build hook (frontend build + KERNELMAP_DB_URL download)
│   └── export_release_db.py    # Export rollback-journal single-file linux-core.db.gz for Releases
├── frontend/                   # React + React Flow + ELKjs interactive ERD UI
│   ├── public/
│   │   ├── logo.png            # 256x256 navbar brand mark
│   │   └── favicon.png         # 64x64 browser tab icon
│   └── src/
│       ├── components/         # TopBar, StructTableNode, InspectorDrawer, CodeBlock, Modals
│       └── utils/              # cHighlight (line-preserving C tokenizer), sourceLinks (Elixir/GitHub)
└── tests/
    ├── fixtures/mini_kernel/   # Synthetic C kernel-like test fixture
    └── test_pipeline.py        # End-to-end indexer, verifier, DB & API tests
```

## Architecture

```text
compile_commands.json + C Sources
        ↓
Clang AST Indexer (indexer.py) ──→ SQLite DB (schema.sql / db.py) ←── YAML Overlays (overlays/*.yaml)
                                          ↑             ↓
                              Verifier (verifier.py)   FastAPI (api.py)
                                                        ↓
                                                React ERD UI (frontend/)
```

### Layer Responsibilities

- **Indexer (`indexer.py`)**: Parses TUs via `libclang`, deduplicates by Clang USR, filters macro noise, keeps header-defined structs by default (`header_structs_only=True`), classifies function visibility (`public_api`, `inline_helper`, `subsystem_header`, `c_static`) and lifecycle roles, and invokes `source_resolver.py` for missing `.c` bodies.
- **Source Resolver (`source_resolver.py`)**: Pass 2 lookup across `.c` source files (excluding `drivers/`/`sound/`/`samples/`/`tools/`) to attach implementations and kernel-doc comments to header-declared APIs whose TUs were outside compile scope.
- **Syscalls (`syscalls.py`)**: Extracts `SYSCALL_DEFINE0..6` implementations across core kernel subsystems (`mm`, `fs`, `kernel`, `ipc`, `net`, `security`, `block`, `io_uring`), signatures, comments, and direct/call-graph/overlay links to structs.
- **Database Repository (`db.py`)**: Canonical SQLite access layer. Owns connections, schema init, bulk writes, FTS5 search, bounded multi-seed BFS traversal (`hide_plumbing`, boundary stop-lists), and YAML overlay persistence/application.
- **Verifier (`verifier.py`)**: Independently validates DB facts against compiled DWARF `.o` files (`DW_TAG_structure_type`, `DW_TAG_union_type`, and `DW_TAG_typedef` via `pyelftools`), optional BTF (`bpftool`), and on-disk source slices; records `verification_results` and upgrades confidence to `verified`.
- **API (`api.py`)**: Thin HTTP transport under `/api/v1`. Validates input with Pydantic, delegates queries/mutations to `db.py`, enforces `--read-only` when serving publicly, and serves `frontend/dist` (including root `favicon.png`/`logo.png`) when built.
- **Frontend (`frontend/`)**: Neutral obsidian SQL-table ERD (`@xyflow/react` + `elkjs`), `kernelMap` mascot branding + shareable URL query state (`?preset=...&struct=...`), 12 OS Control Block top-bar presets (PCB, Thread, Namespaces, Memory, VFS, Network + More dropdown for FD Table, Block I/O, Cgroups, Slab & Zones, Signals, Security), edge-click link navigator & focus mode, line-numbered `<CodeBlock />` with C syntax highlighting & copy/expand controls, clickable Bootlin Elixir / exact-commit GitHub source links, syscall hover previews, and a drag-resizable tabbed inspector (`Functions | Docs & Source | Fields | Overlays`, hiding `Overlays` in read-only mode). Zero business/DB logic in UI components.

## API Conventions

All REST endpoints live under `/api/v1`:

- `GET /api/v1/meta`: Snapshot metadata, `read_only` flag, counts, function visibility counts, and verification coverage summary.
- `GET /api/v1/search?q=...&limit=30`: FTS5 search across structs, functions, and syscalls.
- `GET /api/v1/graph?seed=...&depth=1&direction=outgoing&boundary=...&max_nodes=45&hide_plumbing=true`: Bounded multi-seed BFS subgraph.
- `GET /api/v1/structs/{struct_id}`: Struct layout, source, comment, verification checks, linked syscalls, and functions grouped by role (sorted by core-header affinity & visibility).
- `GET /api/v1/functions/{function_id}`: Function source, declaration/definition locations, comments, and linked structs.
- `GET /api/v1/syscalls/{syscall_id}`: Syscall `SYSCALL_DEFINE` source, signature, summary, comments, and linked structs.
- `POST /api/v1/overlays`: Add/update manual semantic edge (`list_head`, `rb_node`, `manual`), persisted to YAML and applied live to SQLite.

Errors return standard FastAPI JSON responses (`400`/`404`/`422`) without raw stack traces.

## Database & Provenance Rules

- Always access SQLite through `backend/documenter/db.py` (`Database` class); never scatter raw SQL across API routes or UI.
- Struct and function deduplication across translation units uses Clang USR (`UNIQUE(snapshot_id, usr)`).
- Every `struct_edges` and `function_struct_links` row carries `source` (`clang_ast | heuristic | manual`) and `confidence` (`exact | heuristic | verified`).
- Manual overlays in `overlays/*.yaml` are keyed by `(from_struct, from_field, to_struct)` names rather than integer IDs so re-indexing never destroys manual annotations.

## State Management & UI

- Client-only React state synced with `/api/v1/*` via `frontend/src/api/client.ts`.
- Graph layout uses `elkjs` (`frontend/src/layout/elkLayout.ts`) with dynamic node heights derived from visible field counts.
- Icons use `lucide-react` exclusively; never use emojis in the UI.

## Important Capabilities

- `db.py` (`Database`): Canonical SQLite access, `get_subgraph` BFS with boundary stop-lists, `search`, `get_struct_detail`, `get_function_detail`, `apply_overlay_file`, `upsert_overlay_entry`.
- `indexer.py` (`index_compile_commands`): Parallel `libclang` AST extraction, compiler flag sanitizer, USR deduplication, lifecycle role classification.
- `verifier.py` (`verify_snapshot`): DWARF layout verification, optional BTF layout check, and source round-trip integrity checks.

## What AI Must Not Do

- Do not access or mutate SQLite outside `backend/documenter/db.py`.
- Do not delete `drivers/` from cloned target repositories (`repos/linux`); filter directories in build targets and indexer include/exclude rules instead.
- Do not key persistent YAML overlays on autoincrement integer database IDs.
- Do not use emojis anywhere in frontend UI components (use `lucide-react`).
- Do not run `git commit` or `git push` unless explicitly requested.

## Maintenance Rules

Update `PROJECT_MAP.md` whenever modules, API endpoints, database schema tables, or layer boundaries change.
