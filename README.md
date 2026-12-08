<div align="center">
  <img src="docs/logo.png" width="96" alt="kernelMap logo" />
  <h1>kernelMap</h1>
  <p><strong>C &amp; Linux Kernel Struct Explorer, Knowledge Base, and DWARF/BTF Verifier</strong></p>
</div>

A struct-centric C codebase explorer, SQLite knowledge base, and DWARF/BTF verifier with an interactive SQL-style entity-relationship UI. Built generically for any C repository with `compile_commands.json`, paired with first-class Linux kernel adapters (`SYSCALL_DEFINE*` mapping, OS Control Block views, shareable deep links, and Bootlin Elixir / GitHub source links).

![kernelMap UI showing the Network Control Block graph, resizable inspector, line-numbered code viewer, and clickable Bootlin Elixir paths](docs/screenshot.png)

---

## Highlights

- **Interactive SQL-Style Struct ERD (`@xyflow/react` + `elkjs`)**: Renders C structs and unions as relational tables with pointer/embedded/array/list handles, clickable edge-to-edge navigation (`EdgeNavigatorBar`), and boundary/plumbing stop-lists (`list_head`, `spinlock_t`, `atomic_t`, `refcount_t`).
- **12 Curated Linux OS Control Block Views**:
  - **Primary bar (6)**: **PCB**, **Thread**, **Namespaces**, **Memory**, **VFS**, **Network**
  - **Additional views (`More`) (6)**: **FD Table**, **Block I/O**, **Cgroups**, **Slab & Zones**, **Signals**, **Security**
- **Header-First Hybrid Clang Indexer**: Parses compiled translation units via `libclang`, keeps header-defined structs and declarations noise-free (filtering macro/tracepoint noise and excluding `drivers/` by default), flattens anonymous union/struct layouts with exact bit offsets, and classifies function lifecycle roles (`returns`, `initializes`, `takes`, `destroys`) and API visibility (`public_api`, `inline_helper`, `subsystem_header`, `c_static`).
- **Pass 2 `.c` Body & Comment Resolver**: Automatically scans uncompiled `.c` subsystem sources (`source_resolver.py`) to attach full C definitions and kernel-doc comments to header-declared APIs.
- **Linux `SYSCALL_DEFINE*` Extraction (`syscalls.py`)**: Extracts syscall signatures, bodies, and comments across `mm/`, `fs/`, `kernel/`, `ipc/`, `net/`, `security/`, `block/`, and `io_uring/`, links them to kernel structs via direct body references, 1-hop call graphs, and YAML overlays, and shows hover previews + full source modals in the UI.
- **Independent Verification (`verifier.py`)**: Cross-checks indexed structs, unions, and `typedef` records against compiled ELF DWARF debug info (`pyelftools`), optional kernel BTF (`bpftool`), and on-disk header/source slices.
- **Ergonomic Source Reading**: Drag-resizable right inspector with a Widen/Restore toggle, line-numbered syntax-highlighted code blocks with Copy & Expand (`CodeBlock.tsx`), shareable URL query state (`?preset=network&struct=socket` or `?seed=...&depth=1`), and clickable **Bootlin Elixir** (default) or exact-commit **GitHub** links across every struct, function, syscall, and code line.
- **Persistent YAML Semantic Overlays (`overlays/*.yaml`)**: Keyed by stable struct/field names (never database integer IDs) so manual `list_head` / `container_of` edges, struct notes, and syscall annotations survive re-indexing. Supports `--read-only` mode for public web deployments.

---

## Architecture

```text
compile_commands.json + C Sources
        │
        ▼
Clang AST Indexer (indexer.py) ──► SQLite DB + FTS5 (db.py / schema.sql) ◄── YAML Overlays (overlays/*.yaml)
   + Pass 2 .c Resolver                     ▲                  │
   + Syscall Extractor                      │                  ▼
                                   Verifier (verifier.py)  FastAPI (/api/v1/*)
                                                               │
                                                               ▼
                                                    React + React Flow UI (frontend/)
```

See [PROJECT_MAP.md](PROJECT_MAP.md) for layer boundaries, database conventions, and module ownership.

---

## Snapshot Metrics (Linux `7.4.0-rc6` @ `36727e33d`)

Scoped build covering `mm/` and core VFS `fs/*.o` (`89` indexed translation units, excluding `drivers/`), enriched with kernel-wide header pass-2 resolution (`2,970` `.c` files scanned) and `SYSCALL_DEFINE*` extraction:

- **Structs / Unions**: `2,746` (`18,815` fields, `4,232` struct edges)
- **Functions**: `17,533` (`27,699` function-to-struct role links; `3,283` bodies resolved from `.c` files via Pass 2)
- **System Calls**: `447` extracted `SYSCALL_DEFINE*` entries (`679` syscall-struct links; `55` curated summaries)
- **Verification**: `1,049 / 1,049` checked DWARF structs verified (`0` mismatches); `100%` of edges `verified` or `exact`
- **Database Footprint**: `38 MB` SQLite file (`~10.6 MB` gzipped)

---

## Quickstart

### Prerequisites

- **Python** `3.11+`
- **Node.js** `20+` and `npm`
- **System `libclang`** (tested with `libclang-21`)
- *(Optional, for Linux kernel indexing)* `clang`, `flex`, `bison`, `bc`, `perl`, `libelf-dev`, and optionally `bpftool`

### 1. Clone, Install Backend & Build Frontend

```bash
git clone git@github.com:mouad-suuu/kernelMap.git
cd kernelMap

python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/pip install -e backend

cd frontend
npm install
npm run build
cd ..
```

### Option A — Index & Explore the Linux Kernel

1. Shallow-clone Linux into `repos/linux`, configure with DWARF debug info (without objtool), build `mm/` + core VFS `fs/*.o`, and generate `repos/linux/compile_commands.json`:

   ```bash
   ./scripts/setup_linux.sh
   ```

2. Index headers, resolve `.c` bodies, extract syscalls, and apply overlays:

   ```bash
   .venv/bin/documenter index \
     --compile-commands repos/linux/compile_commands.json \
     --repo-root repos/linux \
     --db data/linux-core.db \
     --overlay overlays/linux-core.yaml \
     --repo-name linux
   ```

3. Verify extracted layouts against compiled DWARF object files and on-disk sources:

   ```bash
   .venv/bin/documenter verify \
     --db data/linux-core.db \
     --repo-root repos/linux \
     --obj-dir repos/linux/mm \
     --obj-dir repos/linux/fs
   ```

4. Serve the API + UI:

   ```bash
   .venv/bin/documenter serve \
     --db data/linux-core.db \
     --overlay overlays/linux-core.yaml \
     --frontend-dist frontend/dist
   ```

   Open **http://127.0.0.1:8000**.

### Option B — Index Any C Repository

1. Generate `compile_commands.json` in your target C project (e.g., `cmake -DCMAKE_EXPORT_COMPILE_COMMANDS=ON`, `bear -- make`, or Kbuild `gen_compile_commands.py`) and compile with `-g` if you want DWARF verification.
2. Index, verify, and serve:

   ```bash
   .venv/bin/documenter index \
     --compile-commands /path/to/repo/compile_commands.json \
     --repo-root /path/to/repo \
     --db data/project.db \
     --include "src/,include/" \
     --exclude "third_party/,tests/"

   .venv/bin/documenter verify \
     --db data/project.db \
     --repo-root /path/to/repo \
     --obj-dir /path/to/repo/build

   .venv/bin/documenter serve \
     --db data/project.db \
     --frontend-dist frontend/dist
   ```

   Pass `--include-c-structs` if you also want file-local structs defined in `.c` files rather than headers only.

---

## CLI Reference

- `documenter index`: Parse `compile_commands.json` into SQLite (`--include`, `--exclude`, `--jobs`, `--include-c-structs`, `--no-resolve-bodies`, `--overlay`, `--max-tus`).
- `documenter verify`: Verify struct/union/typedef layouts against compiled DWARF `.o` files (`--obj-dir`, repeatable), optional BTF (`--btf`), and source slices (`--roundtrip-limit`).
- `documenter enrich-syscalls`: Re-apply YAML overlays and re-extract `SYSCALL_DEFINE*` mappings on an existing SQLite DB without re-running Clang.
- `documenter stats`: Print snapshot counts, visibility breakdown, verification coverage, and top connected structs.
- `documenter serve`: Launch the FastAPI server (`--host`, `--port`, `--overlay`, `--frontend-dist`, `--read-only` / `KERNELMAP_READ_ONLY=1`).

## Deploying on Vercel (Recommended Free Web Hosting)

`kernelMap` is preconfigured for **Vercel** via [vercel.json](vercel.json), [api/index.py](api/index.py), root [requirements.txt](requirements.txt), and [scripts/vercel_build.sh](scripts/vercel_build.sh). The frontend is served from Vercel's edge CDN while `/api/*` runs FastAPI against an immutable read-only SQLite snapshot (`?mode=ro&immutable=1`).

1. Export a clean, single-file compressed snapshot (`~10.6 MiB`) without committing binaries to Git:

   ```bash
   python3 scripts/export_release_db.py --src data/linux-core.db --out data/linux-core.db.gz
   ```

2. Push your repo to GitHub (`git@github.com:mouad-suuu/kernelMap.git`) and attach `data/linux-core.db.gz` to a **GitHub Release** (e.g. `v0.1.0-linux-7.4`), then copy its direct download URL.
3. Import the GitHub repository in **Vercel** and add one Environment Variable:
   - `KERNELMAP_DB_URL` = `https://github.com/mouad-suuu/kernelMap/releases/download/<tag>/linux-core.db.gz`
4. Click **Deploy**. `scripts/vercel_build.sh` builds `frontend/dist`, downloads and decompresses the snapshot into `data/linux-core.db`, and bundles it into the read-only Python function (`POST /api/v1/overlays` returns `403`, and the UI hides the `Overlays` tab).

## Deploying with Docker (Self-Hosted / Render / Fly.io)

Serving a built snapshot requires only `fastapi`, `uvicorn`, and `pyyaml` (`backend/requirements-web.txt` — no `libclang` or kernel headers at runtime) and defaults to `--read-only` mode so public visitors cannot mutate overlays:

```bash
# Build the slim multi-stage web image (Node build + Python 3.12-slim runtime)
docker build -t kernelmap .

# Serve an indexed SQLite snapshot read-only on port 8000
docker run --rm -p 8000:8000 \
  -v "$(pwd)/data:/app/data:ro" \
  kernelmap
```

Shareable URLs are supported directly via query parameters such as `?preset=network&struct=socket` or `?seed=task_struct&depth=1`.

## REST API (`/api/v1`)

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/meta` | Snapshot metadata, `read_only` flag, counts, visibility stats, verification percentages, default boundary/plumbing lists |
| `GET /api/v1/search?q=...&limit=30` | FTS5 search across structs, functions, and syscalls |
| `GET /api/v1/graph?seed=...&depth=1&direction=outgoing&hide_plumbing=true` | Bounded multi-seed subgraph with boundary stop-lists and manual overlays |
| `GET /api/v1/structs/{struct_id}` | Struct layout, C source slice, kernel-doc comment, verification logs, syscalls, and functions grouped by role |
| `GET /api/v1/functions/{function_id}` | Function header decl, `.c` definition location/source, comments, and linked structs |
| `GET /api/v1/syscalls/{syscall_id}` | `SYSCALL_DEFINE*` source, signature, summary, and linked structs |
| `POST /api/v1/overlays` | Persist a manual edge (`list_head`, `rb_node`, `manual`) or struct note to YAML and update SQLite live (returns `403` in `--read-only` mode) |

---

## Development & Testing

```bash
# Run end-to-end backend, indexer, DWARF verifier, and FastAPI API tests
.venv/bin/pytest -v

# Type-check and build production frontend assets
cd frontend && npm run build

# Run Vite dev server with /api proxy to port 8000
cd frontend && npm run dev
```
