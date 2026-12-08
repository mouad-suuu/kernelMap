import { Handle, Position, type NodeProps } from "@xyflow/react";
import {
  AlertTriangle,
  ArrowRight,
  Box,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDashed,
  Crosshair,
  ExternalLink,
  Plus,
} from "lucide-react";
import { getVisibleRelationalFields } from "../layout/elkLayout";
import type { GraphNodeData } from "../types/graph";
import {
  buildSourceUrl,
  getProviderLabel,
  type SourceLinkProvider,
  type SourceRepoMeta,
} from "../utils/sourceLinks";

export interface StructNodePayload extends Record<string, unknown> {
  structData: GraphNodeData;
  connectedFieldIds: number[];
  isSelected: boolean;
  focusState: "normal" | "focused" | "dimmed";
  allRelationalExpanded: boolean;
  scalarsExpanded: boolean;
  sourceProvider: SourceLinkProvider;
  repoMeta?: SourceRepoMeta;
  onToggleAllRelational: (structId: number) => void;
  onToggleScalars: (structId: number) => void;
  onExpandBoundary: (structName: string) => void;
  onFocusSeed: (structName: string) => void;
  onClickConnectedField: (structId: number, fieldId: number) => void;
}

function StatusIcon({ status }: { status: GraphNodeData["verification_status"] }) {
  if (status === "verified") {
    return (
      <span title="Layout verified against DWARF">
        <CheckCircle2 size={13} color="#22c55e" />
      </span>
    );
  }
  if (status === "mismatch") {
    return (
      <span title="DWARF layout mismatch detected">
        <AlertTriangle size={13} color="#ef4444" />
      </span>
    );
  }
  return (
    <span title="Not yet cross-checked with DWARF">
      <CircleDashed size={13} color="#71717a" />
    </span>
  );
}

function formatOffset(offsetBits: number | null): string {
  if (offsetBits === null || offsetBits < 0) return "";
  if (offsetBits % 8 === 0) {
    return `+0x${(offsetBits / 8).toString(16)}`;
  }
  return `+${offsetBits}b`;
}

function basename(path: string): string {
  const parts = path.split("/");
  return parts[parts.length - 1] || path;
}

export function StructTableNode({ data }: NodeProps) {
  const payload = data as StructNodePayload;
  const st = payload.structData;
  const connectedSet = new Set(payload.connectedFieldIds || []);
  const focusCls =
    payload.focusState === "focused"
      ? "focused"
      : payload.focusState === "dimmed"
      ? "dimmed"
      : "";

  if (st.is_boundary) {
    return (
      <div
        className={`struct-node boundary ${focusCls} ${
          payload.isSelected ? "selected" : ""
        }`}
      >
        <Handle
          type="target"
          position={Position.Left}
          id="struct-in"
          style={{ background: "#71717a", width: 8, height: 8 }}
        />
        <div className="struct-header">
          <div className="struct-header-top">
            <div className="struct-title">
              <Box size={13} color="#a1a1aa" />
              <span>{st.name}</span>
            </div>
            <button
              className="expand-boundary-btn"
              onClick={(e) => {
                e.stopPropagation();
                payload.onExpandBoundary(st.name);
              }}
              title="Remove from boundary stop-list and expand"
            >
              <Plus size={11} />
              Expand
            </button>
          </div>
          <div className="struct-meta-line">
            <span>boundary ({st.size_bytes != null ? `${st.size_bytes}B` : "fwd"})</span>
            <span>{st.unexpanded_edge_count} links</span>
          </div>
        </div>
        <Handle
          type="source"
          position={Position.Right}
          id="struct-out"
          style={{ background: "#71717a", width: 7, height: 7 }}
        />
      </div>
    );
  }

  const { visible, hiddenCount, scalars } = getVisibleRelationalFields(
    st,
    connectedSet,
    payload.allRelationalExpanded
  );
  const shownScalars = payload.scalarsExpanded ? scalars.slice(0, 24) : [];
  const totalFns = Object.values(st.function_counts || {}).reduce(
    (acc, n) => acc + n,
    0
  );

  return (
    <div
      className={`struct-node ${st.is_seed ? "seed" : ""} ${focusCls} ${
        payload.isSelected ? "selected" : ""
      }`}
    >
      <Handle
        type="target"
        position={Position.Left}
        id="struct-in"
        style={{ background: "#e4e4e7", width: 8, height: 8, top: 26 }}
      />
      <Handle
        type="source"
        position={Position.Right}
        id="struct-out"
        style={{ background: "#71717a", width: 7, height: 7, top: 26 }}
      />

      <div className="struct-header">
        <div className="struct-header-top">
          <div className="struct-title" title={`${st.kind} ${st.name}`}>
            <Box size={13} color={st.is_seed ? "#f4f4f5" : "#a1a1aa"} />
            <span>
              {st.kind} {st.name}
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <button
              className="icon-btn"
              title={`Expand 1 hop from ${st.name}`}
              onClick={(e) => {
                e.stopPropagation();
                payload.onFocusSeed(st.name);
              }}
            >
              <Crosshair size={11} />
            </button>
            <StatusIcon status={st.verification_status} />
          </div>
        </div>
        <div className="struct-meta-line">
          {(() => {
            const locText = `${basename(st.defining_file)}:${st.defining_line}`;
            const sourceUrl = buildSourceUrl(
              st.defining_file,
              st.defining_line,
              payload.sourceProvider,
              payload.repoMeta
            );
            const providerLabel = getProviderLabel(
              payload.sourceProvider,
              payload.repoMeta?.repoCommit
            );
            return sourceUrl ? (
              <a
                className="source-link subtle nodrag"
                href={sourceUrl}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => e.stopPropagation()}
                onDoubleClick={(e) => e.stopPropagation()}
                title={`Open ${st.defining_file}:${st.defining_line} in ${providerLabel}`}
              >
                <span>{locText}</span>
                <ExternalLink size={9} />
              </a>
            ) : (
              <span title={st.defining_file}>{locText}</span>
            );
          })()}
          <span>
            {st.size_bytes != null ? `${st.size_bytes} bytes` : "opaque"}
          </span>
        </div>
      </div>

      <div className="field-list">
        {visible.map((f) => {
          const isConnected = connectedSet.has(f.id);
          return (
            <div
              key={f.id}
              className={`field-row relational ${isConnected ? "connected" : ""}`}
              title={
                isConnected
                  ? `${f.type_spelling} — click to highlight edge`
                  : f.type_spelling
              }
              onClick={
                isConnected
                  ? (e) => {
                      e.stopPropagation();
                      payload.onClickConnectedField(st.id, f.id);
                    }
                  : undefined
              }
            >
              <div className="field-name">
                <span className="field-kind-tag">
                  {f.edge_kind === "pointer"
                    ? "PTR"
                    : f.edge_kind === "embedded"
                    ? "EMB"
                    : f.edge_kind === "list_head"
                    ? "LIST"
                    : f.edge_kind === "rb_node"
                    ? "RB"
                    : "ARR"}
                </span>
                <span>{f.name}</span>
              </div>
              <div className="field-type">
                {f.target_struct_name ?? f.type_spelling}{" "}
                <span style={{ color: "#71717a" }}>
                  {formatOffset(f.offset_bits)}
                </span>
                {isConnected && (
                  <ArrowRight
                    size={10}
                    color="#d4d4d8"
                    style={{ marginLeft: 3, verticalAlign: "middle" }}
                  />
                )}
              </div>
              <Handle
                type="source"
                position={Position.Right}
                id={`field-${f.id}`}
                style={{
                  background: isConnected ? "#e4e4e7" : "#52525b",
                  width: isConnected ? 8 : 6,
                  height: isConnected ? 8 : 6,
                  right: -4,
                }}
              />
            </div>
          );
        })}

        {(hiddenCount > 0 || payload.allRelationalExpanded) && (
          <button
            className="scalar-toggle-btn"
            onClick={(e) => {
              e.stopPropagation();
              payload.onToggleAllRelational(st.id);
            }}
          >
            {payload.allRelationalExpanded ? (
              <ChevronDown size={13} />
            ) : (
              <ChevronRight size={13} />
            )}
            <span>
              {payload.allRelationalExpanded
                ? "Collapse extra struct links"
                : `+${hiddenCount} other struct links`}
            </span>
          </button>
        )}

        {scalars.length > 0 && (
          <button
            className="scalar-toggle-btn"
            onClick={(e) => {
              e.stopPropagation();
              payload.onToggleScalars(st.id);
            }}
          >
            {payload.scalarsExpanded ? (
              <ChevronDown size={13} />
            ) : (
              <ChevronRight size={13} />
            )}
            <span>
              {payload.scalarsExpanded ? "Hide" : "Show"} {scalars.length} scalar fields
            </span>
          </button>
        )}

        {shownScalars.map((f) => (
          <div key={f.id} className="field-row scalar" title={f.type_spelling}>
            <div className="field-name">
              <span>{f.name}</span>
            </div>
            <div className="field-type">
              {f.type_spelling} {formatOffset(f.offset_bits)}
            </div>
          </div>
        ))}
      </div>

      <div className="struct-footer">
        <span>{totalFns} fn links</span>
        <span>
          {st.unexpanded_edge_count > 0
            ? `+${st.unexpanded_edge_count} off-canvas`
            : "all links shown"}
        </span>
      </div>
    </div>
  );
}
