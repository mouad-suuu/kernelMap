import ELK from "elkjs/lib/elk.bundled.js";
import type { Edge, Node } from "@xyflow/react";
import type { FieldItem, GraphNodeData } from "../types/graph";

const elk = new ELK();

export const RELATIONAL_EDGE_KINDS = new Set([
  "embedded",
  "pointer",
  "array",
  "list_head",
  "rb_node",
]);

export function splitStructFields(
  fields: FieldItem[],
  connectedFieldIds?: Set<number>
): {
  connected: FieldItem[];
  otherRelational: FieldItem[];
  scalars: FieldItem[];
} {
  const connected: FieldItem[] = [];
  const otherRelational: FieldItem[] = [];
  const scalars: FieldItem[] = [];

  for (const f of fields) {
    if (f.name.startsWith("<anon ")) continue;
    if (RELATIONAL_EDGE_KINDS.has(f.edge_kind) && f.target_struct_id !== null) {
      if (connectedFieldIds && connectedFieldIds.has(f.id)) {
        connected.push(f);
      } else {
        otherRelational.push(f);
      }
    } else {
      scalars.push(f);
    }
  }
  return { connected, otherRelational, scalars };
}

export function getVisibleRelationalFields(
  nodeData: GraphNodeData,
  connectedFieldIds: Set<number> | undefined,
  allRelationalExpanded: boolean
): {
  visible: FieldItem[];
  hiddenCount: number;
  scalars: FieldItem[];
} {
  const { connected, otherRelational, scalars } = splitStructFields(
    nodeData.fields,
    connectedFieldIds
  );

  // On seed nodes (or compact nodes with <= 6 relational fields), show all up to 14 by default.
  const allRel = [...connected, ...otherRelational];
  const defaultCompact =
    !allRelationalExpanded && !nodeData.is_seed && allRel.length > 6;

  if (defaultCompact && connected.length > 0) {
    const visible = connected.slice(0, 16);
    return {
      visible,
      hiddenCount: Math.max(0, allRel.length - visible.length),
      scalars,
    };
  }

  const maxShown = allRelationalExpanded ? 28 : 14;
  const visible = allRel.slice(0, maxShown);
  return {
    visible,
    hiddenCount: Math.max(0, allRel.length - visible.length),
    scalars,
  };
}

export function estimateNodeSize(
  nodeData: GraphNodeData,
  connectedFieldIds: Set<number> | undefined,
  allRelationalExpanded: boolean,
  scalarsExpanded: boolean
): { width: number; height: number } {
  if (nodeData.is_boundary) {
    return { width: 240, height: 68 };
  }
  const { visible, hiddenCount, scalars } = getVisibleRelationalFields(
    nodeData,
    connectedFieldIds,
    allRelationalExpanded
  );
  const shownScalars = scalarsExpanded ? Math.min(scalars.length, 24) : 0;
  const headerH = 62;
  const rowH = 26;
  const relToggleH = hiddenCount > 0 || allRelationalExpanded ? 28 : 0;
  const scalarToggleH = scalars.length > 0 ? 28 : 0;
  const footerH = 26;
  const totalRows = visible.length + shownScalars;
  const height = Math.max(
    112,
    headerH + totalRows * rowH + relToggleH + scalarToggleH + footerH
  );
  return { width: 315, height };
}

export async function layoutGraphWithElk(
  rfNodes: Node[],
  rfEdges: Edge[],
  connectedMap: Map<number, Set<number>>,
  expandedRelMap: Record<number, boolean>,
  expandedScalarMap: Record<number, boolean>
): Promise<Node[]> {
  if (rfNodes.length === 0) return rfNodes;

  const elkNodes = rfNodes.map((node) => {
    const data = node.data as { structData: GraphNodeData };
    const sid = data.structData.id;
    const { width, height } = estimateNodeSize(
      data.structData,
      connectedMap.get(sid),
      Boolean(expandedRelMap[sid]),
      Boolean(expandedScalarMap[sid])
    );
    return {
      id: node.id,
      width,
      height,
    };
  });

  const elkEdges = rfEdges
    .filter((e) => e.source !== e.target)
    .map((edge) => ({
      id: edge.id,
      sources: [edge.source],
      targets: [edge.target],
    }));

  const layout = await elk.layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "RIGHT",
      "elk.spacing.nodeNode": "52",
      "elk.layered.spacing.nodeNodeBetweenLayers": "135",
      "elk.layered.spacing.edgeNodeBetweenLayers": "38",
      "elk.edgeRouting": "ORTHOGONAL",
      "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
    },
    children: elkNodes,
    edges: elkEdges,
  });

  const posById = new Map<string, { x: number; y: number }>();
  for (const child of layout.children ?? []) {
    posById.set(child.id, { x: child.x ?? 0, y: child.y ?? 0 });
  }

  return rfNodes.map((n) => ({
    ...n,
    position: posById.get(n.id) ?? n.position,
  }));
}
