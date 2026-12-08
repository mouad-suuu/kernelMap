import type {
  FunctionDetailResponse,
  GraphResponse,
  MetaResponse,
  OverlayCreatePayload,
  SearchResponse,
  StructDetailResponse,
  SyscallDetailResponse,
} from "../types/graph";

const API_BASE = "/api/v1";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) {
        detail = String(body.detail);
      }
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export function fetchMeta(): Promise<MetaResponse> {
  return requestJson<MetaResponse>(`${API_BASE}/meta`);
}

export function searchSymbols(query: string, limit = 25): Promise<SearchResponse> {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  return requestJson<SearchResponse>(`${API_BASE}/search?${params}`);
}

export function fetchGraph(opts: {
  seed: string;
  depth: number;
  direction: string;
  boundary: string[];
  maxNodes: number;
  hidePlumbing: boolean;
}): Promise<GraphResponse> {
  const params = new URLSearchParams({
    seed: opts.seed,
    depth: String(opts.depth),
    direction: opts.direction,
    boundary: opts.boundary.join(","),
    max_nodes: String(opts.maxNodes),
    hide_plumbing: String(opts.hidePlumbing),
  });
  return requestJson<GraphResponse>(`${API_BASE}/graph?${params}`);
}

export function fetchStructDetail(structId: number): Promise<StructDetailResponse> {
  return requestJson<StructDetailResponse>(`${API_BASE}/structs/${structId}`);
}

export function fetchFunctionDetail(functionId: number): Promise<FunctionDetailResponse> {
  return requestJson<FunctionDetailResponse>(`${API_BASE}/functions/${functionId}`);
}

export function fetchSyscallDetail(syscallId: number): Promise<SyscallDetailResponse> {
  return requestJson<SyscallDetailResponse>(`${API_BASE}/syscalls/${syscallId}`);
}

export function createOverlay(payload: OverlayCreatePayload): Promise<unknown> {
  return requestJson(`${API_BASE}/overlays`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}
