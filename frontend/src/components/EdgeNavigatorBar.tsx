import { ArrowLeft, ArrowRight, Maximize2, X } from "lucide-react";
import type { GraphEdgeData, GraphNodeData } from "../types/graph";

interface EdgeNavigatorBarProps {
  edge: GraphEdgeData;
  sourceNode: GraphNodeData | undefined;
  targetNode: GraphNodeData | undefined;
  onJumpToNode: (structId: number) => void;
  onFrameBoth: (sourceId: number, targetId: number) => void;
  onClose: () => void;
}

export function EdgeNavigatorBar({
  edge,
  sourceNode,
  targetNode,
  onJumpToNode,
  onFrameBoth,
  onClose,
}: EdgeNavigatorBarProps) {
  const fromName = sourceNode?.name ?? String(edge.from_struct_id);
  const toName = targetNode?.name ?? String(edge.to_struct_id);
  const fieldPart = edge.from_field_name ? `.${edge.from_field_name}` : "";

  return (
    <div className="edge-navigator">
      <div className="edge-nav-info">
        <span className="edge-nav-symbol">
          {fromName}
          <span style={{ color: "#f59e0b" }}>{fieldPart}</span>
        </span>
        <span className="edge-nav-meta">
          {edge.kind} · {edge.confidence}
        </span>
        <ArrowRight size={13} color="#a1a1aa" />
        <span className="edge-nav-symbol">{toName}</span>
        {edge.label && edge.label !== edge.from_field_dot_path && (
          <span className="edge-nav-label" title={edge.label}>
            ({edge.label})
          </span>
        )}
      </div>

      <div className="edge-nav-actions">
        <button
          className="secondary-btn"
          onClick={() => onJumpToNode(edge.from_struct_id)}
          title={`Pan & inspect ${fromName}`}
        >
          <ArrowLeft size={12} />
          <span>{fromName}</span>
        </button>

        <button
          className="secondary-btn"
          onClick={() => onFrameBoth(edge.from_struct_id, edge.to_struct_id)}
          title="Frame both connected structs"
        >
          <Maximize2 size={12} />
          <span>Frame Both</span>
        </button>

        <button
          className="primary-btn"
          style={{ padding: "4px 9px", fontSize: 11.5 }}
          onClick={() => onJumpToNode(edge.to_struct_id)}
          title={`Pan & inspect ${toName}`}
        >
          <span>{toName}</span>
          <ArrowRight size={12} />
        </button>

        <button
          className="icon-btn"
          onClick={onClose}
          title="Clear link focus (Esc)"
        >
          <X size={14} />
        </button>
      </div>
    </div>
  );
}
