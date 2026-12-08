"""Thin FastAPI REST backend under /api/v1 + optional built frontend serving."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .db import DEFAULT_BOUNDARY_STRUCTS, Database


class OverlayCreateRequest(BaseModel):
    from_struct: str | None = None
    from_field: str | None = ""
    to_struct: str | None = None
    kind: str = Field(default="list_head")
    label: str = Field(default="")
    confidence: str = Field(default="verified")
    struct_name: str | None = None
    note: str | None = None


def create_app(
    db_path: str | Path,
    overlay_path: str | Path | None = None,
    frontend_dist: str | Path | None = None,
    read_only: bool = False,
) -> FastAPI:
    app = FastAPI(title="kernelMap API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    db = Database(db_path, read_only=read_only)
    default_overlay = Path(overlay_path) if overlay_path else Path("overlays/custom.yaml")

    @app.get("/api/v1/meta")
    def get_meta() -> dict[str, Any]:
        return {**db.get_meta(), "read_only": read_only}

    @app.get("/api/v1/search")
    def search(
        q: str = Query(default="", min_length=0),
        limit: int = Query(default=30, ge=1, le=100),
    ) -> dict[str, Any]:
        return db.search(q, limit=limit)

    @app.get("/api/v1/graph")
    def get_graph(
        seed: str = Query(..., description="Struct name, numeric ID, or comma-separated seeds"),
        depth: int = Query(default=1, ge=0, le=4),
        direction: str = Query(default="outgoing"),
        boundary: str | None = Query(default=None),
        max_nodes: int = Query(default=45, ge=1, le=150),
        confidence: str = Query(default="all"),
        hide_plumbing: bool = Query(default=True),
    ) -> dict[str, Any]:
        if boundary is None:
            boundary_list = list(DEFAULT_BOUNDARY_STRUCTS)
        elif boundary.strip() == "":
            boundary_list = []
        else:
            boundary_list = [b.strip() for b in boundary.split(",") if b.strip()]

        graph = db.get_subgraph(
            seed=seed,
            depth=depth,
            boundary_names=boundary_list,
            direction=direction,
            max_nodes=max_nodes,
            min_confidence=confidence,
            hide_plumbing=hide_plumbing,
        )
        if graph is None:
            raise HTTPException(status_code=404, detail=f"Struct '{seed}' not found")
        return graph

    @app.get("/api/v1/structs/{struct_id}")
    def get_struct_detail(struct_id: int) -> dict[str, Any]:
        detail = db.get_struct_detail(struct_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"Struct {struct_id} not found")
        return detail

    @app.get("/api/v1/functions/{function_id}")
    def get_function_detail(function_id: int) -> dict[str, Any]:
        detail = db.get_function_detail(function_id)
        if detail is None:
            raise HTTPException(
                status_code=404, detail=f"Function {function_id} not found"
            )
        return detail

    @app.get("/api/v1/syscalls/{syscall_id}")
    def get_syscall_detail(syscall_id: int) -> dict[str, Any]:
        detail = db.get_syscall_detail(syscall_id)
        if detail is None:
            raise HTTPException(
                status_code=404, detail=f"Syscall {syscall_id} not found"
            )
        return detail

    @app.post("/api/v1/overlays")
    def upsert_overlay(payload: OverlayCreateRequest) -> dict[str, Any]:
        if read_only:
            raise HTTPException(
                status_code=403,
                detail="Server is running in read-only mode.",
            )
        if not (payload.from_struct and payload.to_struct) and not (
            payload.struct_name and payload.note is not None
        ):
            raise HTTPException(
                status_code=400,
                detail="Provide either (from_struct, to_struct) or (struct_name, note).",
            )
        try:
            res = db.upsert_overlay_entry(
                default_overlay,
                payload.model_dump(exclude_none=True),
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "ok", "overlay_file": str(default_overlay), **res}

    if frontend_dist:
        dist_dir = Path(frontend_dist).resolve()
        if dist_dir.is_dir():
            assets_dir = dist_dir / "assets"
            if assets_dir.is_dir():
                app.mount(
                    "/assets",
                    StaticFiles(directory=str(assets_dir)),
                    name="assets",
                )

            @app.get("/")
            def serve_index() -> FileResponse:
                return FileResponse(dist_dir / "index.html")

            @app.get("/{asset_name}")
            def serve_root_asset(asset_name: str) -> FileResponse:
                if (
                    not asset_name
                    or asset_name in {"api", "docs", "redoc", "openapi.json"}
                    or "/" in asset_name
                    or "\\" in asset_name
                ):
                    raise HTTPException(status_code=404, detail="Not found")
                candidate = (dist_dir / asset_name).resolve()
                if candidate.parent != dist_dir or not candidate.is_file():
                    raise HTTPException(status_code=404, detail="Not found")
                return FileResponse(candidate)

    return app
