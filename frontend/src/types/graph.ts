export type ConfidenceLevel = "verified" | "exact" | "heuristic";
export type VerificationStatus = "verified" | "unverified" | "mismatch";
export type FunctionVisibility =
  | "public_api"
  | "inline_helper"
  | "subsystem_header"
  | "c_static";
export type SourceOrigin = "clang_ast" | "source_lookup";
export type EdgeKind =
  | "embedded"
  | "pointer"
  | "array"
  | "list_head"
  | "rb_node"
  | "manual";

export interface FieldItem {
  id: number;
  struct_id: number;
  parent_field_id: number | null;
  name: string;
  dot_path: string;
  type_spelling: string;
  canonical_type: string;
  target_struct_id: number | null;
  target_struct_name: string | null;
  edge_kind: string;
  offset_bits: number | null;
  size_bits: number | null;
  is_const: number;
  raw_comment: string;
  field_order: number;
}

export interface GraphNodeData {
  id: number;
  snapshot_id: number;
  usr: string;
  name: string;
  kind: "struct" | "union";
  defining_file: string;
  defining_line: number;
  end_line: number;
  size_bytes: number | null;
  raw_comment: string;
  notes: string;
  is_anonymous: number;
  verification_status: VerificationStatus;
  is_seed: boolean;
  is_boundary: boolean;
  depth: number;
  unexpanded_edge_count: number;
  fields: FieldItem[];
  function_counts: Record<string, number>;
}

export interface GraphEdgeData {
  id: number;
  from_struct_id: number;
  from_field_id: number | null;
  from_field_name: string | null;
  from_field_dot_path: string | null;
  to_struct_id: number;
  kind: EdgeKind;
  label: string;
  source: "clang_ast" | "heuristic" | "manual";
  confidence: ConfidenceLevel;
}

export interface GraphResponse {
  seed: string;
  seed_id: number;
  seed_ids?: number[];
  depth: number;
  direction: string;
  hide_plumbing?: boolean;
  truncated: boolean;
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
}

export interface MetaResponse {
  snapshot: {
    id: number;
    repo_name: string;
    repo_commit: string;
    config_hash: string;
    arch: string;
    compiler_version: string;
    scope_json: string;
    created_at: string;
  } | null;
  counts: Record<string, number>;
  verification: {
    structs?: Record<VerificationStatus, number>;
    checked_structs?: number;
    checked_pass_pct?: number;
    edges_by_confidence?: Record<ConfidenceLevel, number>;
    struct_verified_pct?: number;
    edge_exact_or_verified_pct?: number;
  };
  function_visibility_counts?: Record<string, number>;
  default_boundaries?: string[];
  plumbing_structs?: string[];
  read_only?: boolean;
}

export interface SearchResponse {
  structs: Array<{
    id: number;
    name: string;
    kind: string;
    defining_file: string;
    defining_line: number;
    size_bytes: number | null;
    verification_status: VerificationStatus;
    raw_comment: string;
  }>;
  functions: Array<{
    id: number;
    name: string;
    return_type: string;
    signature: string;
    decl_file: string;
    def_file: string;
    def_line: number | null;
    is_static_inline: number;
  }>;
  syscalls?: Array<{
    id: number;
    name: string;
    signature: string;
    def_file: string;
    def_line: number;
    summary: string;
    doc_comment: string;
  }>;
}

export interface FunctionLinkItem {
  id: number;
  name: string;
  return_type: string;
  signature: string;
  decl_file: string;
  decl_line: number | null;
  def_file: string;
  def_line: number | null;
  decl_comment: string;
  def_comment: string;
  is_static_inline: number;
  visibility?: FunctionVisibility;
  source_origin?: SourceOrigin;
  has_source?: boolean;
  is_core_header?: boolean;
  role: string;
  param_name: string;
  is_const: number;
  source: string;
  confidence: ConfidenceLevel;
}

export interface SyscallLinkItem {
  id: number;
  name: string;
  signature: string;
  def_file: string;
  def_line: number;
  summary: string;
  doc_comment: string;
  reason: string;
  source: "body_ref" | "call_graph" | "manual";
  confidence: ConfidenceLevel;
}

export interface StructDetailResponse {
  struct: GraphNodeData & { source_code: string };
  fields: FieldItem[];
  verifications: Array<{
    id: number;
    check_kind: string;
    status: "pass" | "mismatch" | "skipped";
    details: string;
    checked_at: string;
  }>;
  outgoing_edges: Array<GraphEdgeData & { to_struct_name: string }>;
  incoming_edges: Array<GraphEdgeData & { from_struct_name: string }>;
  functions_by_role: Record<string, FunctionLinkItem[]>;
  visibility_counts?: Record<string, number>;
  syscalls?: SyscallLinkItem[];
}

export interface FunctionDetailResponse {
  function: {
    id: number;
    name: string;
    return_type: string;
    signature: string;
    decl_file: string;
    decl_line: number | null;
    def_file: string;
    def_line: number | null;
    def_end_line: number | null;
    decl_comment: string;
    def_comment: string;
    source_code: string;
    is_static_inline: number;
    visibility?: FunctionVisibility;
    source_origin?: SourceOrigin;
  };
  linked_structs: Array<{
    struct_id: number;
    struct_name: string;
    kind: string;
    defining_file: string;
    defining_line: number;
    role: string;
    param_name: string;
    is_const: number;
    source: string;
    confidence: ConfidenceLevel;
  }>;
}

export interface SyscallDetailResponse {
  syscall: {
    id: number;
    name: string;
    signature: string;
    def_file: string;
    def_line: number;
    def_end_line: number;
    summary: string;
    doc_comment: string;
    source_code: string;
  };
  linked_structs: Array<{
    struct_id: number;
    struct_name: string;
    kind: string;
    defining_file: string;
    defining_line: number;
    reason: string;
    source: string;
    confidence: ConfidenceLevel;
  }>;
}

export interface OverlayCreatePayload {
  from_struct?: string;
  from_field?: string;
  to_struct?: string;
  kind?: string;
  label?: string;
  confidence?: string;
  struct_name?: string;
  note?: string;
}
