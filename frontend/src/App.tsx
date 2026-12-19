import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { AlertCircle, RotateCcw, ShieldCheck } from "lucide-react";

import {
  createOverlay,
  fetchFunctionDetail,
  fetchGraph,
  fetchMeta,
  fetchStructDetail,
  fetchSyscallDetail,
} from "./api/client";
import { AboutModal } from "./components/AboutModal";
import { EdgeNavigatorBar } from "./components/EdgeNavigatorBar";
import { FunctionModal } from "./components/FunctionModal";
import { InspectorDrawer } from "./components/InspectorDrawer";
import {
  StructTableNode,
  type StructNodePayload,
} from "./components/StructTableNode";
import { SyscallModal } from "./components/SyscallModal";
import {
  CONTROL_BLOCK_PRESETS,
  TopBar,
  type ControlBlockPreset,
} from "./components/TopBar";
import {
  getVisibleRelationalFields,
  layoutGraphWithElk,
} from "./layout/elkLayout";
import {
  loadSourceProvider,
  saveSourceProvider,
  type SourceLinkProvider,
  type SourceRepoMeta,
} from "./utils/sourceLinks";
import type {
  FunctionDetailResponse,
  GraphEdgeData,
  GraphNodeData,
  GraphResponse,
  MetaResponse,
  OverlayCreatePayload,
  StructDetailResponse,
  SyscallDetailResponse,
} from "./types/graph";

const nodeTypes = {
  structTable: StructTableNode,
};

const INITIAL_BOUNDARIES = [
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
];

function edgeStrokeColor(edge: GraphEdgeData): string {
  if (edge.source === "manual" || edge.kind === "list_head" || edge.kind === "rb_node") {
    return "#f59e0b";
  }
  if (edge.confidence === "verified") return "#22c55e";
  return "#a1a1aa";
}

function buildFlowElements(opts: {
  graph: GraphResponse;
  selectedStructId: number | null;
  selectedEdgeId: number | null;
  hoveredEdgeId: number | null;
  hoveredNodeId: number | null;
  showAllLabels: boolean;
  expandedRelational: Record<number, boolean>;
  expandedScalars: Record<number, boolean>;
  sourceProvider: SourceLinkProvider;
  repoMeta?: SourceRepoMeta;
  handlers: {
    onToggleAllRelational: (structId: number) => void;
    onToggleScalars: (structId: number) => void;
    onExpandBoundary: (structName: string) => void;
    onFocusSeed: (structName: string) => void;
    onClickConnectedField: (structId: number, fieldId: number) => void;
  };
}): { nodes: Node[]; edges: Edge[]; connectedMap: Map<number, Set<number>> } {
  const {
    graph,
    selectedStructId,
    selectedEdgeId,
    hoveredEdgeId,
    hoveredNodeId,
    showAllLabels,
    expandedRelational,
    expandedScalars,
    sourceProvider,
    repoMeta,
    handlers,
  } = opts;

  const connectedMap = new Map<number, Set<number>>();
  for (const st of graph.nodes) {
    connectedMap.set(st.id, new Set<number>());
  }
  for (const e of graph.edges) {
    if (e.from_field_id !== null) {
      connectedMap.get(e.from_struct_id)?.add(e.from_field_id);
    }
  }

  const activeEdgeId = selectedEdgeId ?? hoveredEdgeId;
  const activeEdge =
    activeEdgeId !== null
      ? graph.edges.find((e) => e.id === activeEdgeId) ?? null
      : null;

  const focusedNodeIds = new Set<number>();
  const focusedEdgeIds = new Set<number>();
  if (activeEdge) {
    focusedEdgeIds.add(activeEdge.id);
    focusedNodeIds.add(activeEdge.from_struct_id);
    focusedNodeIds.add(activeEdge.to_struct_id);
  } else if (hoveredNodeId !== null) {
    focusedNodeIds.add(hoveredNodeId);
    for (const e of graph.edges) {
      if (e.from_struct_id === hoveredNodeId || e.to_struct_id === hoveredNodeId) {
        focusedEdgeIds.add(e.id);
        focusedNodeIds.add(e.from_struct_id);
        focusedNodeIds.add(e.to_struct_id);
      }
    }
  }
  const hasFocus = focusedNodeIds.size > 0;

  const visibleFieldHandlesByNode = new Map<number, Set<number>>();
  const nodes: Node[] = graph.nodes.map((st) => {
    const connSet = connectedMap.get(st.id);
    const { visible } = getVisibleRelationalFields(
      st,
      connSet,
      Boolean(expandedRelational[st.id])
    );
    visibleFieldHandlesByNode.set(
      st.id,
      new Set(st.is_boundary ? [] : visible.map((f) => f.id))
    );

    const focusState: "normal" | "focused" | "dimmed" = !hasFocus
      ? "normal"
      : focusedNodeIds.has(st.id)
      ? "focused"
      : "dimmed";

    const payload: StructNodePayload = {
      structData: st,
      connectedFieldIds: Array.from(connSet ?? []),
      isSelected: selectedStructId === st.id,
      focusState,
      allRelationalExpanded: Boolean(expandedRelational[st.id]),
      scalarsExpanded: Boolean(expandedScalars[st.id]),
      sourceProvider,
      repoMeta,
      onToggleAllRelational: handlers.onToggleAllRelational,
      onToggleScalars: handlers.onToggleScalars,
      onExpandBoundary: handlers.onExpandBoundary,
      onFocusSeed: handlers.onFocusSeed,
      onClickConnectedField: handlers.onClickConnectedField,
    };

    return {
      id: String(st.id),
      type: "structTable",
      position: { x: 0, y: 0 },
      data: payload,
    };
  });

  const edges: Edge[] = graph.edges.map((e) => {
    const visibleHandles = visibleFieldHandlesByNode.get(e.from_struct_id);
    const useFieldHandle =
      e.from_field_id !== null && visibleHandles?.has(e.from_field_id);
    const color = edgeStrokeColor(e);
    const isManualOrIntrusive =
      e.source === "manual" || e.kind === "list_head" || e.kind === "rb_node";
    const isFocused = focusedEdgeIds.has(e.id);
    const isDimmed = hasFocus && !isFocused;

    const showLabel = showAllLabels || isFocused;
    const edgeLabel = e.from_field_name
      ? `${e.from_field_name} (${e.kind})`
      : e.label || e.kind;

    return {
      id: `edge-${e.id}`,
      source: String(e.from_struct_id),
      target: String(e.to_struct_id),
      sourceHandle: useFieldHandle ? `field-${e.from_field_id}` : "struct-out",
      targetHandle: "struct-in",
      type: e.from_struct_id === e.to_struct_id ? "default" : "smoothstep",
      animated: e.source === "manual" || selectedEdgeId === e.id,
      zIndex: isFocused ? 20 : 1,
      label: showLabel ? edgeLabel : undefined,
      labelStyle: {
        fill: isFocused ? "#f4f4f5" : "#d4d4d8",
        fontSize: isFocused ? 11 : 10,
        fontWeight: isFocused ? 700 : 400,
        fontFamily: "var(--mono)",
      },
      labelBgStyle: {
        fill: "#111113",
        fillOpacity: isFocused ? 0.96 : 0.88,
      },
      labelBgPadding: [4, 3],
      style: {
        stroke: isFocused ? "#f4f4f5" : color,
        strokeWidth: isFocused ? 2.6 : isManualOrIntrusive ? 2.0 : 1.5,
        opacity: isDimmed ? 0.14 : isFocused ? 1 : 0.85,
        strokeDasharray: isManualOrIntrusive ? "3 3" : undefined,
      },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color: isFocused ? "#f4f4f5" : color,
        width: 15,
        height: 15,
      },
    };
  });

  return { nodes, edges, connectedMap };
}

const DEFAULT_PRESET = CONTROL_BLOCK_PRESETS.find((p) => p.id === "memory")!;
const DRAWER_WIDTH_STORAGE_KEY = "documenter:drawerWidth";

function parseInitialRoute(): {
  seed: string;
  depth: number;
  structName: string | null;
} {
  try {
    const params = new URLSearchParams(window.location.search);
    const presetId = params.get("preset");
    const preset = presetId
      ? CONTROL_BLOCK_PRESETS.find((p) => p.id === presetId)
      : undefined;
    const seedParam = params.get("seed")?.trim();
    const depthRaw = params.get("depth");
    const depthParsed = depthRaw !== null ? Number(depthRaw) : NaN;
    const structName = params.get("struct")?.trim() || null;

    if (preset) {
      return {
        seed: preset.seed,
        depth: Number.isFinite(depthParsed)
          ? Math.max(0, Math.min(2, Math.round(depthParsed)))
          : preset.depth,
        structName,
      };
    }
    if (seedParam) {
      return {
        seed: seedParam,
        depth: Number.isFinite(depthParsed)
          ? Math.max(0, Math.min(2, Math.round(depthParsed)))
          : 1,
        structName,
      };
    }
    if (structName) {
      return {
        seed: structName,
        depth: Number.isFinite(depthParsed)
          ? Math.max(0, Math.min(2, Math.round(depthParsed)))
          : 1,
        structName,
      };
    }
  } catch {
    // Ignore malformed query strings
  }
  return {
    seed: DEFAULT_PRESET.seed,
    depth: DEFAULT_PRESET.depth,
    structName: null,
  };
}

function loadInitialDrawerWidth(): number {
  try {
    const raw = window.localStorage.getItem(DRAWER_WIDTH_STORAGE_KEY);
    if (raw) {
      const parsed = Number(raw);
      if (Number.isFinite(parsed) && parsed >= 360) {
        const maxW = Math.min(1100, Math.floor(window.innerWidth * 0.78));
        return Math.max(360, Math.min(maxW, Math.round(parsed)));
      }
    }
  } catch {
    // Ignore storage errors
  }
  return 500;
}

function ExplorerApp() {
  const [initialRoute] = useState(() => parseInitialRoute());
  const pendingStructRef = useRef<string | null>(initialRoute.structName);
  const fetchSeqRef = useRef(0);
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [seed, setSeed] = useState(initialRoute.seed);
  const [depth, setDepth] = useState(initialRoute.depth);
  const [direction, setDirection] = useState("outgoing");
  const [hidePlumbing, setHidePlumbing] = useState(true);
  const [showAllLabels, setShowAllLabels] = useState(false);
  const [sourceProvider, setSourceProvider] = useState<SourceLinkProvider>(() =>
    loadSourceProvider()
  );
  const [drawerWidth, setDrawerWidth] = useState<number>(() =>
    loadInitialDrawerWidth()
  );
  const [boundaries, setBoundaries] = useState<string[]>(INITIAL_BOUNDARIES);
  const [defaultBoundaries, setDefaultBoundaries] =
    useState<string[]>(INITIAL_BOUNDARIES);

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [graphError, setGraphError] = useState<string | null>(null);
  const [loadingGraph, setLoadingGraph] = useState(false);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [expandedRelational, setExpandedRelational] = useState<
    Record<number, boolean>
  >({});
  const [expandedScalars, setExpandedScalars] = useState<Record<number, boolean>>(
    {}
  );

  const [selectedStructId, setSelectedStructId] = useState<number | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<number | null>(null);
  const [hoveredEdgeId, setHoveredEdgeId] = useState<number | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<number | null>(null);

  const [structDetail, setStructDetail] = useState<StructDetailResponse | null>(
    null
  );
  const [loadingStruct, setLoadingStruct] = useState(false);

  const [selectedFunctionId, setSelectedFunctionId] = useState<number | null>(
    null
  );
  const [functionDetail, setFunctionDetail] =
    useState<FunctionDetailResponse | null>(null);
  const [loadingFunction, setLoadingFunction] = useState(false);

  const [selectedSyscallId, setSelectedSyscallId] = useState<number | null>(
    null
  );
  const [syscallDetail, setSyscallDetail] =
    useState<SyscallDetailResponse | null>(null);
  const [loadingSyscall, setLoadingSyscall] = useState(false);
  const [aboutOpen, setAboutOpen] = useState(false);

  const { fitView } = useReactFlow();

  const repoMeta = useMemo<SourceRepoMeta>(
    () => ({
      repoName: meta?.snapshot?.repo_name,
      repoCommit: meta?.snapshot?.repo_commit,
    }),
    [meta]
  );

  const handleToggleSourceProvider = useCallback(() => {
    setSourceProvider((prev) => {
      const next: SourceLinkProvider = prev === "elixir" ? "github" : "elixir";
      saveSourceProvider(next);
      return next;
    });
  }, []);

  const handleDrawerWidthChange = useCallback((nextWidth: number) => {
    setDrawerWidth(nextWidth);
    try {
      window.localStorage.setItem(DRAWER_WIDTH_STORAGE_KEY, String(nextWidth));
    } catch {
      // Ignore storage errors
    }
  }, []);

  useEffect(() => {
    fetchMeta()
      .then((m) => {
        setMeta(m);
        if (m.default_boundaries && m.default_boundaries.length > 0) {
          setDefaultBoundaries(m.default_boundaries);
        }
      })
      .catch(() => {
        setMeta(null);
      });
  }, []);

  const loadGraph = useCallback(async () => {
    const seq = ++fetchSeqRef.current;
    setLoadingGraph(true);
    setGraphError(null);
    setSelectedEdgeId(null);
    setHoveredEdgeId(null);
    try {
      const data = await fetchGraph({
        seed,
        depth,
        direction,
        boundary: boundaries,
        maxNodes: 45,
        hidePlumbing,
      });
      if (seq !== fetchSeqRef.current) return;
      const wanted = pendingStructRef.current;
      const initialMatch = wanted
        ? data.nodes.find((n) => n.name === wanted)
        : undefined;
      pendingStructRef.current = null;
      setGraph(data);
      setSelectedStructId(initialMatch ? initialMatch.id : data.seed_id);
    } catch (err) {
      if (seq !== fetchSeqRef.current) return;
      setGraph(null);
      setNodes([]);
      setEdges([]);
      setGraphError(
        err instanceof Error ? err.message : "Failed to load graph."
      );
    } finally {
      if (seq === fetchSeqRef.current) {
        setLoadingGraph(false);
      }
    }
  }, [seed, depth, direction, boundaries, hidePlumbing, setEdges, setNodes]);

  useEffect(() => {
    void loadGraph();
  }, [loadGraph]);

  const handleToggleAllRelational = useCallback((structId: number) => {
    setExpandedRelational((prev) => ({
      ...prev,
      [structId]: !prev[structId],
    }));
  }, []);

  const handleToggleScalars = useCallback((structId: number) => {
    setExpandedScalars((prev) => ({
      ...prev,
      [structId]: !prev[structId],
    }));
  }, []);

  const handleExpandBoundary = useCallback((structName: string) => {
    setBoundaries((prev) => prev.filter((b) => b !== structName));
  }, []);

  const handleFocusSeed = useCallback((structName: string) => {
    pendingStructRef.current = null;
    setSeed(structName);
    setDepth((d) => (d === 0 ? 1 : d));
    setExpandedRelational({});
    setExpandedScalars({});
  }, []);

  const handleSelectPreset = useCallback((preset: ControlBlockPreset) => {
    pendingStructRef.current = null;
    setSeed(preset.seed);
    setDepth(preset.depth);
    setExpandedRelational({});
    setExpandedScalars({});
  }, []);

  const handleClickConnectedField = useCallback(
    (structId: number, fieldId: number) => {
      if (!graph) return;
      const match = graph.edges.find(
        (e) => e.from_struct_id === structId && e.from_field_id === fieldId
      );
      if (match) {
        setSelectedEdgeId(match.id);
      }
    },
    [graph]
  );

  const handlers = useMemo(
    () => ({
      onToggleAllRelational: handleToggleAllRelational,
      onToggleScalars: handleToggleScalars,
      onExpandBoundary: handleExpandBoundary,
      onFocusSeed: handleFocusSeed,
      onClickConnectedField: handleClickConnectedField,
    }),
    [
      handleToggleAllRelational,
      handleToggleScalars,
      handleExpandBoundary,
      handleFocusSeed,
      handleClickConnectedField,
    ]
  );

  useEffect(() => {
    if (!graph) return;
    let cancelled = false;
    let timerId: number | undefined;
    const { nodes: rawNodes, edges: rawEdges, connectedMap } = buildFlowElements({
      graph,
      selectedStructId,
      selectedEdgeId,
      hoveredEdgeId,
      hoveredNodeId,
      showAllLabels,
      expandedRelational,
      expandedScalars,
      sourceProvider,
      repoMeta,
      handlers,
    });
    layoutGraphWithElk(
      rawNodes,
      rawEdges,
      connectedMap,
      expandedRelational,
      expandedScalars
    )
      .then((laidOutNodes) => {
        if (!cancelled) {
          setNodes(laidOutNodes);
          setEdges(rawEdges);
          timerId = window.setTimeout(() => {
            void fitView({ padding: 0.16, duration: 180 });
          }, 70);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setNodes(rawNodes);
          setEdges(rawEdges);
        }
      });
    return () => {
      cancelled = true;
      if (timerId !== undefined) window.clearTimeout(timerId);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph, expandedRelational, expandedScalars, handlers, setNodes, setEdges, fitView]);

  useEffect(() => {
    if (!graph) return;
    const { nodes: styledNodes, edges: styledEdges } = buildFlowElements({
      graph,
      selectedStructId,
      selectedEdgeId,
      hoveredEdgeId,
      hoveredNodeId,
      showAllLabels,
      expandedRelational,
      expandedScalars,
      sourceProvider,
      repoMeta,
      handlers,
    });
    const styleByNodeId = new Map(styledNodes.map((n) => [n.id, n.data]));
    setNodes((prev) =>
      prev.map((n) => {
        const nextData = styleByNodeId.get(n.id);
        return nextData ? { ...n, data: nextData } : n;
      })
    );
    setEdges(styledEdges);
  }, [
    graph,
    selectedStructId,
    selectedEdgeId,
    hoveredEdgeId,
    hoveredNodeId,
    showAllLabels,
    expandedRelational,
    expandedScalars,
    sourceProvider,
    repoMeta,
    handlers,
    setNodes,
    setEdges,
  ]);

  useEffect(() => {
    if (!graph || loadingGraph) return;
    try {
      const params = new URLSearchParams();
      const matchedPreset = CONTROL_BLOCK_PRESETS.find(
        (p) => p.seed === seed && p.depth === depth
      );
      if (matchedPreset) {
        params.set("preset", matchedPreset.id);
      } else {
        params.set("seed", seed);
        params.set("depth", String(depth));
      }
      const activeNode =
        selectedStructId !== null
          ? graph.nodes.find((n) => n.id === selectedStructId)
          : undefined;
      if (activeNode) {
        params.set("struct", activeNode.name);
      }
      const nextSearch = `?${params.toString()}`;
      if (window.location.search !== nextSearch) {
        window.history.replaceState(
          null,
          "",
          `${window.location.pathname}${nextSearch}${window.location.hash}`
        );
      }
    } catch {
      // Ignore history API errors
    }
  }, [graph, loadingGraph, seed, depth, selectedStructId]);

  const isDrawerOpen = selectedStructId !== null;
  useEffect(() => {
    if (!graph) return;
    const timerId = window.setTimeout(() => {
      void fitView({ padding: 0.16, duration: 180 });
    }, 80);
    return () => window.clearTimeout(timerId);
  }, [isDrawerOpen, graph, fitView]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.key === "Escape" &&
        selectedFunctionId === null &&
        selectedSyscallId === null &&
        selectedEdgeId !== null
      ) {
        setSelectedEdgeId(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedFunctionId, selectedSyscallId, selectedEdgeId]);

  useEffect(() => {
    if (selectedStructId === null) {
      setStructDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingStruct(true);
    fetchStructDetail(selectedStructId)
      .then((d) => {
        if (!cancelled) setStructDetail(d);
      })
      .catch(() => {
        if (!cancelled) setStructDetail(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingStruct(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedStructId]);

  useEffect(() => {
    if (selectedFunctionId === null) {
      setFunctionDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingFunction(true);
    fetchFunctionDetail(selectedFunctionId)
      .then((d) => {
        if (!cancelled) setFunctionDetail(d);
      })
      .catch(() => {
        if (!cancelled) setFunctionDetail(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingFunction(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedFunctionId]);

  useEffect(() => {
    if (selectedSyscallId === null) {
      setSyscallDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingSyscall(true);
    fetchSyscallDetail(selectedSyscallId)
      .then((d) => {
        if (!cancelled) setSyscallDetail(d);
      })
      .catch(() => {
        if (!cancelled) setSyscallDetail(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingSyscall(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedSyscallId]);

  const handleAddOverlay = useCallback(
    async (payload: OverlayCreatePayload) => {
      await createOverlay(payload);
      await loadGraph();
      if (selectedStructId !== null) {
        const refreshed = await fetchStructDetail(selectedStructId);
        setStructDetail(refreshed);
      }
    },
    [loadGraph, selectedStructId]
  );

  const onCanvasStructIds = useMemo(
    () => new Set((graph?.nodes ?? []).map((n) => n.id)),
    [graph]
  );

  const handleJumpToNode = useCallback(
    (structId: number) => {
      setSelectedStructId(structId);
      if (onCanvasStructIds.has(structId)) {
        void fitView({
          nodes: [{ id: String(structId) }],
          padding: 0.45,
          duration: 280,
          maxZoom: 1.25,
        });
      }
    },
    [onCanvasStructIds, fitView]
  );

  const handleFrameBoth = useCallback(
    (sourceId: number, targetId: number) => {
      void fitView({
        nodes: [{ id: String(sourceId) }, { id: String(targetId) }],
        padding: 0.28,
        duration: 280,
        maxZoom: 1.2,
      });
    },
    [fitView]
  );

  const activeBoundaryNodes = useMemo(
    () => (graph?.nodes ?? []).filter((n) => n.is_boundary),
    [graph]
  );

  const nodeById = useMemo(() => {
    const map = new Map<number, GraphNodeData>();
    for (const n of graph?.nodes ?? []) {
      map.set(n.id, n);
    }
    return map;
  }, [graph]);

  const selectedEdge = useMemo(() => {
    if (selectedEdgeId === null || !graph) return null;
    return graph.edges.find((e) => e.id === selectedEdgeId) ?? null;
  }, [graph, selectedEdgeId]);

  return (
    <div className="app-shell">
      <TopBar
        meta={meta}
        seed={seed}
        depth={depth}
        direction={direction}
        hidePlumbing={hidePlumbing}
        showAllLabels={showAllLabels}
        sourceProvider={sourceProvider}
        onSelectPreset={handleSelectPreset}
        onSelectSeed={handleFocusSeed}
        onOpenFunction={(fid) => setSelectedFunctionId(fid)}
        onOpenSyscall={(scid) => setSelectedSyscallId(scid)}
        onDepthChange={setDepth}
        onDirectionChange={setDirection}
        onTogglePlumbing={() => setHidePlumbing((v) => !v)}
        onToggleLabels={() => setShowAllLabels((v) => !v)}
        onToggleSourceProvider={handleToggleSourceProvider}
        onOpenAbout={() => setAboutOpen(true)}
      />

      <div className="workspace">
        <div className="canvas-wrap">
          <div className="boundary-bar">
            {activeBoundaryNodes.length > 0 && (
              <>
                <span style={{ color: "var(--text-secondary)", fontWeight: 600 }}>
                  Boundaries ({activeBoundaryNodes.length}):
                </span>
                {activeBoundaryNodes.slice(0, 5).map((bn) => (
                  <button
                    key={bn.id}
                    className="boundary-chip"
                    onClick={() => handleExpandBoundary(bn.name)}
                    title={`Click to un-stop and expand ${bn.name}`}
                  >
                    <span>{bn.name}</span>
                    <span style={{ color: "var(--text-primary)" }}>+</span>
                  </button>
                ))}
              </>
            )}
            {boundaries.length < defaultBoundaries.length && (
              <button
                className="boundary-chip"
                onClick={() => setBoundaries(defaultBoundaries)}
                title="Restore default stop-list"
              >
                <RotateCcw size={10} />
                <span>Reset</span>
              </button>
            )}
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 10,
                color: "var(--text-secondary)",
              }}
            >
              <span>
                {graph ? `${graph.nodes.length} structs · ${graph.edges.length} links` : ""}
              </span>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                <ShieldCheck size={12} color="#22c55e" />
                verified
              </span>
              <span style={{ color: "#f59e0b" }}>intrusive / manual</span>
            </span>
          </div>

          {graphError && (
            <div className="empty-banner">
              <AlertCircle size={28} color="#f59e0b" />
              <div style={{ fontSize: 14, color: "var(--text-primary)" }}>{graphError}</div>
              <div style={{ fontSize: 12 }}>
                Search for any indexed struct in the top bar or pick a Control Block view above.
              </div>
            </div>
          )}

          {loadingGraph && !graph && (
            <div className="empty-banner">
              <div>Loading struct relationship graph...</div>
            </div>
          )}

          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={(_, node) => setSelectedStructId(Number(node.id))}
            onNodeDoubleClick={(_, node) => {
              const data = node.data as StructNodePayload;
              handleFocusSeed(data.structData.name);
            }}
            onNodeMouseEnter={(_, node) => setHoveredNodeId(Number(node.id))}
            onNodeMouseLeave={() => setHoveredNodeId(null)}
            onEdgeClick={(_, edge) => {
              const eid = Number(edge.id.replace("edge-", ""));
              setSelectedEdgeId((prev) => (prev === eid ? null : eid));
            }}
            onEdgeMouseEnter={(_, edge) => {
              setHoveredEdgeId(Number(edge.id.replace("edge-", "")));
            }}
            onEdgeMouseLeave={() => setHoveredEdgeId(null)}
            onPaneClick={() => setSelectedEdgeId(null)}
            fitView
            fitViewOptions={{ padding: 0.16 }}
            minZoom={0.12}
            maxZoom={2}
            proOptions={{ hideAttribution: true }}
          >
            <Background color="#202024" gap={20} />
            <Controls />
            <MiniMap
              nodeColor={(n) => {
                const payload = n.data as StructNodePayload | undefined;
                if (payload?.structData.is_seed) return "#e4e4e7";
                if (payload?.structData.is_boundary) return "#52525b";
                if (payload?.structData.verification_status === "verified") {
                  return "#22c55e";
                }
                return "#71717a";
              }}
              maskColor="rgba(9, 9, 11, 0.74)"
            />
          </ReactFlow>

          {selectedEdge && (
            <EdgeNavigatorBar
              edge={selectedEdge}
              sourceNode={nodeById.get(selectedEdge.from_struct_id)}
              targetNode={nodeById.get(selectedEdge.to_struct_id)}
              onJumpToNode={handleJumpToNode}
              onFrameBoth={handleFrameBoth}
              onClose={() => setSelectedEdgeId(null)}
            />
          )}
        </div>

        <InspectorDrawer
          detail={structDetail}
          loading={loadingStruct}
          onCanvasStructIds={onCanvasStructIds}
          sourceProvider={sourceProvider}
          repoMeta={repoMeta}
          readOnly={Boolean(meta?.read_only)}
          width={drawerWidth}
          onWidthChange={handleDrawerWidthChange}
          onClose={() => {
            pendingStructRef.current = null;
            setSelectedStructId(null);
          }}
          onOpenFunction={(fid) => setSelectedFunctionId(fid)}
          onOpenSyscall={(scid) => setSelectedSyscallId(scid)}
          onFocusSeed={handleFocusSeed}
          onSelectStructById={handleJumpToNode}
          onAddOverlay={handleAddOverlay}
        />
      </div>

      <FunctionModal
        detail={functionDetail}
        loading={loadingFunction}
        sourceProvider={sourceProvider}
        repoMeta={repoMeta}
        onClose={() => setSelectedFunctionId(null)}
        onSelectStruct={(sid) => handleJumpToNode(sid)}
      />

      <SyscallModal
        detail={syscallDetail}
        loading={loadingSyscall}
        sourceProvider={sourceProvider}
        repoMeta={repoMeta}
        onClose={() => setSelectedSyscallId(null)}
        onSelectStruct={(sid) => handleJumpToNode(sid)}
      />

      <AboutModal
        open={aboutOpen}
        meta={meta}
        onClose={() => setAboutOpen(false)}
      />
    </div>
  );
}

export default function App() {
  return (
    <ReactFlowProvider>
      <ExplorerApp />
    </ReactFlowProvider>
  );
}
