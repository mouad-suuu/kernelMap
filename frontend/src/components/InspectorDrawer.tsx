import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Bookmark,
  CheckCircle2,
  CircleDashed,
  Code2,
  Crosshair,
  ExternalLink,
  FileCode2,
  FileText,
  Layers,
  Lock,
  Maximize2,
  Minimize2,
  PlusCircle,
  Table2,
  Terminal,
  X,
} from "lucide-react";
import type {
  FunctionLinkItem,
  OverlayCreatePayload,
  StructDetailResponse,
  SyscallLinkItem,
} from "../types/graph";
import {
  buildSourceUrl,
  getProviderLabel,
  type SourceLinkProvider,
  type SourceRepoMeta,
} from "../utils/sourceLinks";
import { CodeBlock } from "./CodeBlock";

interface InspectorDrawerProps {
  detail: StructDetailResponse | null;
  loading: boolean;
  onCanvasStructIds: Set<number>;
  sourceProvider: SourceLinkProvider;
  repoMeta?: SourceRepoMeta;
  readOnly?: boolean;
  width: number;
  onWidthChange: (width: number) => void;
  onClose: () => void;
  onOpenFunction: (functionId: number) => void;
  onOpenSyscall: (syscallId: number) => void;
  onFocusSeed: (structName: string) => void;
  onSelectStructById: (structId: number) => void;
  onAddOverlay: (payload: OverlayCreatePayload) => Promise<void>;
}

type DrawerTab = "functions" | "docs" | "fields" | "overlays";
type VisFilter = "public" | "header" | "all";

const ROLE_TABS = [
  { key: "returns", label: "Returns" },
  { key: "initializes", label: "Initializes" },
  { key: "takes", label: "Takes" },
  { key: "destroys", label: "Destroys" },
];

const MIN_DRAWER_WIDTH = 360;

function clampDrawerWidth(w: number): number {
  const maxW =
    typeof window !== "undefined"
      ? Math.min(1100, Math.floor(window.innerWidth * 0.78))
      : 1100;
  return Math.max(MIN_DRAWER_WIDTH, Math.min(maxW, Math.round(w)));
}

function cleanDocSummary(raw: string, symbolName?: string): string {
  if (!raw) return "";
  const lines = raw
    .replace(/\/\*\*?/g, "")
    .replace(/\*\//g, "")
    .split("\n")
    .map((ln) => ln.replace(/^\s*\*?\s?/, "").trim())
    .filter((ln) => ln.length > 0 && !ln.startsWith("@") && !ln.startsWith("Return"));

  let text = lines.join(" ").replace(/\s+/g, " ").trim();
  if (symbolName) {
    const prefixRe = new RegExp(`^${symbolName}(?:\\(\\))?\\s*[-:]\\s*`, "i");
    text = text.replace(prefixRe, "");
  }
  return text;
}

function formatOffset(offsetBits: number | null): string {
  if (offsetBits === null || offsetBits < 0) return "-";
  if (offsetBits % 8 === 0) return `+0x${(offsetBits / 8).toString(16)}`;
  return `+${offsetBits}b`;
}

function basename(path: string): string {
  if (!path) return "";
  const parts = path.split("/");
  return parts[parts.length - 1] || path;
}

function matchesVisFilter(fn: FunctionLinkItem, visFilter: VisFilter): boolean {
  const vis = fn.visibility ?? "c_static";
  if (visFilter === "all") return true;
  if (visFilter === "header") return vis !== "c_static";
  return vis === "public_api" || vis === "subsystem_header";
}

export function InspectorDrawer({
  detail,
  loading,
  onCanvasStructIds,
  sourceProvider,
  repoMeta,
  readOnly = false,
  width,
  onWidthChange,
  onClose,
  onOpenFunction,
  onOpenSyscall,
  onFocusSeed,
  onSelectStructById,
  onAddOverlay,
}: InspectorDrawerProps) {
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("functions");
  const [visFilter, setVisFilter] = useState<VisFilter>("public");
  const [activeRole, setActiveRole] = useState("returns");
  const [fnFilter, setFnFilter] = useState("");
  const [fieldFilter, setFieldFilter] = useState("");
  const [hoveredSyscall, setHoveredSyscall] = useState<SyscallLinkItem | null>(null);
  const [isResizing, setIsResizing] = useState(false);
  const restoreWidthRef = useRef<number>(width < 680 ? width : 500);

  const [toStruct, setToStruct] = useState("");
  const [fromField, setFromField] = useState("");
  const [edgeKind, setEdgeKind] = useState("list_head");
  const [edgeLabel, setEdgeLabel] = useState("");
  const [noteText, setNoteText] = useState("");
  const [overlayMsg, setOverlayMsg] = useState("");
  const [savingOverlay, setSavingOverlay] = useState(false);

  const st = detail?.struct;

  useEffect(() => {
    setHoveredSyscall(null);
  }, [st?.id]);

  const dragCleanupRef = useRef<(() => void) | null>(null);
  useEffect(() => {
    return () => {
      dragCleanupRef.current?.();
    };
  }, []);

  if (!detail && !loading) return null;

  const activeTab: DrawerTab =
    readOnly && drawerTab === "overlays" ? "functions" : drawerTab;
  const isWide = width >= 680;
  const providerLabel = getProviderLabel(sourceProvider, repoMeta?.repoCommit);
  const roleMap = detail?.functions_by_role ?? {};
  const visCounts = detail?.visibility_counts ?? {};
  const syscalls = detail?.syscalls ?? [];

  const publicCount =
    (visCounts.public_api ?? 0) + (visCounts.subsystem_header ?? 0);
  const headerCount = publicCount + (visCounts.inline_helper ?? 0);
  const allCount = headerCount + (visCounts.c_static ?? 0);

  const effectiveVis: VisFilter =
    visFilter === "public" && publicCount === 0 && headerCount > 0
      ? "header"
      : visFilter === "public" && headerCount === 0 && allCount > 0
      ? "all"
      : visFilter;

  const filteredByVis = (roleKey: string): FunctionLinkItem[] =>
    (roleMap[roleKey] ?? []).filter((fn) => matchesVisFilter(fn, effectiveVis));

  const currentFns = filteredByVis(activeRole).filter(
    (fn) =>
      !fnFilter.trim() ||
      fn.name.toLowerCase().includes(fnFilter.trim().toLowerCase()) ||
      fn.signature.toLowerCase().includes(fnFilter.trim().toLowerCase())
  );

  const visibleFields = (detail?.fields ?? []).filter(
    (f) =>
      !f.name.startsWith("<anon ") &&
      (!fieldFilter.trim() ||
        f.name.toLowerCase().includes(fieldFilter.trim().toLowerCase()) ||
        f.type_spelling.toLowerCase().includes(fieldFilter.trim().toLowerCase()))
  );

  const isOffCanvas = st ? !onCanvasStructIds.has(st.id) : false;
  const structSourceUrl = st
    ? buildSourceUrl(st.defining_file, st.defining_line, sourceProvider, repoMeta)
    : null;

  const handleStartResize = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    const startX = e.clientX;
    const startWidth = width;
    setIsResizing(true);
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";

    const onMove = (ev: MouseEvent) => {
      const next = clampDrawerWidth(startWidth + (startX - ev.clientX));
      if (next < 680) {
        restoreWidthRef.current = next;
      }
      onWidthChange(next);
    };

    const cleanup = () => {
      setIsResizing(false);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", cleanup);
      dragCleanupRef.current = null;
    };

    dragCleanupRef.current = cleanup;
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", cleanup);
  };

  const handleToggleWide = () => {
    if (isWide) {
      onWidthChange(clampDrawerWidth(restoreWidthRef.current || 500));
    } else {
      restoreWidthRef.current = width;
      const wideTarget =
        typeof window !== "undefined"
          ? Math.min(780, Math.floor(window.innerWidth * 0.56))
          : 740;
      onWidthChange(clampDrawerWidth(wideTarget));
    }
  };

  const handleSubmitOverlay = async (e: FormEvent) => {
    e.preventDefault();
    if (!st || !toStruct.trim()) return;
    setSavingOverlay(true);
    setOverlayMsg("");
    try {
      await onAddOverlay({
        from_struct: st.name,
        from_field: fromField.trim(),
        to_struct: toStruct.trim(),
        kind: edgeKind,
        label: edgeLabel.trim(),
        confidence: "verified",
      });
      setOverlayMsg("Saved overlay edge to YAML and database.");
      setToStruct("");
      setFromField("");
      setEdgeLabel("");
    } catch (err) {
      setOverlayMsg(err instanceof Error ? err.message : "Failed to save overlay.");
    } finally {
      setSavingOverlay(false);
    }
  };

  const handleSaveNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!st) return;
    setSavingOverlay(true);
    setOverlayMsg("");
    try {
      await onAddOverlay({
        struct_name: st.name,
        note: noteText,
      });
      setOverlayMsg("Saved struct note to YAML overlay.");
    } catch (err) {
      setOverlayMsg(err instanceof Error ? err.message : "Failed to save note.");
    } finally {
      setSavingOverlay(false);
    }
  };

  const hoveredSyscallUrl = hoveredSyscall
    ? buildSourceUrl(
        hoveredSyscall.def_file,
        hoveredSyscall.def_line,
        sourceProvider,
        repoMeta
      )
    : null;

  return (
    <aside
      className={`inspector ${isResizing ? "resizing" : ""}`}
      style={{ width }}
    >
      <div
        className={`inspector-resize-handle ${isResizing ? "active" : ""}`}
        onMouseDown={handleStartResize}
        title="Drag to resize inspector width"
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize inspector sidebar"
      />

      <div className="inspector-header">
        <div style={{ minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <h2 className="inspector-title">
              {st ? `${st.kind} ${st.name}` : "Loading struct..."}
            </h2>
            {st &&
              (st.verification_status === "verified" ? (
                <span className="badge-verified" style={{ padding: "1px 6px", fontSize: 10 }}>
                  <CheckCircle2 size={10} />
                  Verified
                </span>
              ) : st.verification_status === "mismatch" ? (
                <span className="badge-mismatch" style={{ padding: "1px 6px", fontSize: 10 }}>
                  <AlertTriangle size={10} />
                  Mismatch
                </span>
              ) : (
                <span className="badge-neutral" style={{ padding: "1px 6px", fontSize: 10 }}>
                  <CircleDashed size={10} />
                  Unverified
                </span>
              ))}
          </div>
          {st && (
            <div className="inspector-subtitle">
              {structSourceUrl ? (
                <a
                  className="source-link"
                  href={structSourceUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={(e) => e.stopPropagation()}
                  title={`Open ${st.defining_file}:${st.defining_line} in ${providerLabel}`}
                >
                  <span>
                    {st.defining_file}:{st.defining_line}-{st.end_line}
                  </span>
                  <ExternalLink size={10} />
                </a>
              ) : (
                <span>
                  {st.defining_file}:{st.defining_line}-{st.end_line}
                </span>
              )}
              {st.size_bytes != null && (
                <span style={{ color: "var(--text-muted)", marginLeft: 6 }}>
                  ({st.size_bytes}B)
                </span>
              )}
            </div>
          )}
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
          {st && (
            <button
              className={isOffCanvas ? "primary-btn" : "secondary-btn"}
              style={isOffCanvas ? { padding: "4px 9px", fontSize: 11.5 } : undefined}
              onClick={() => onFocusSeed(st.name)}
              title={
                isOffCanvas
                  ? `Load ${st.name} onto graph canvas`
                  : `Explore 1 hop from ${st.name}`
              }
            >
              <Crosshair size={12} />
              {isOffCanvas ? "Show in Graph" : "Explore"}
            </button>
          )}
          <button
            className="icon-btn"
            onClick={handleToggleWide}
            title={isWide ? "Restore sidebar width" : "Widen sidebar for reading"}
            aria-label={isWide ? "Restore sidebar width" : "Widen sidebar"}
          >
            {isWide ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>
          <button className="icon-btn" onClick={onClose} title="Close inspector">
            <X size={15} />
          </button>
        </div>
      </div>

      {st && (
        <div className="drawer-tabs">
          <button
            className={`drawer-tab ${activeTab === "functions" ? "active" : ""}`}
            onClick={() => setDrawerTab("functions")}
          >
            <FileCode2 size={12} />
            <span>Functions ({allCount})</span>
          </button>
          <button
            className={`drawer-tab ${activeTab === "docs" ? "active" : ""}`}
            onClick={() => setDrawerTab("docs")}
          >
            <FileText size={12} />
            <span>Docs &amp; Source</span>
          </button>
          <button
            className={`drawer-tab ${activeTab === "fields" ? "active" : ""}`}
            onClick={() => setDrawerTab("fields")}
          >
            <Table2 size={12} />
            <span>Fields ({visibleFields.length})</span>
          </button>
          {!readOnly && (
            <button
              className={`drawer-tab ${activeTab === "overlays" ? "active" : ""}`}
              onClick={() => {
                setDrawerTab("overlays");
                setNoteText(st.notes || "");
              }}
            >
              <Layers size={12} />
              <span>Overlays</span>
            </button>
          )}
        </div>
      )}

      <div className="inspector-body">
        {loading && !st && (
          <div style={{ color: "var(--text-secondary)" }}>Loading struct details...</div>
        )}

        {st && detail && activeTab === "functions" && (
          <>
            {st.notes && (
              <div className="summary-note-banner">
                <Bookmark size={13} color="#a1a1aa" style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{st.notes}</span>
              </div>
            )}

            {syscalls.length > 0 && (
              <div
                className="section-card syscall-section"
                onMouseLeave={() => setHoveredSyscall(null)}
              >
                <div className="section-heading">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "#f59e0b" }}>
                    <Terminal size={13} />
                    System Calls ({syscalls.length})
                  </span>
                  <span style={{ fontSize: 10, fontWeight: 500, textTransform: "none", color: "var(--text-muted)" }}>
                    Hover to preview · Click for source
                  </span>
                </div>

                <div className="syscall-pills-wrap">
                  {syscalls.slice(0, 18).map((sc) => {
                    const isHovered = hoveredSyscall?.id === sc.id;
                    return (
                      <button
                        key={sc.id}
                        className={`syscall-pill ${isHovered ? "active" : ""}`}
                        onMouseEnter={() => setHoveredSyscall(sc)}
                        onFocus={() => setHoveredSyscall(sc)}
                        onClick={() => onOpenSyscall(sc.id)}
                      >
                        <Terminal size={10} />
                        <span>{sc.name}()</span>
                      </button>
                    );
                  })}
                </div>

                {hoveredSyscall && (
                  <div className="syscall-preview-card">
                    <div className="syscall-preview-head">
                      <span className="syscall-preview-name">
                        SYSCALL {hoveredSyscall.name}()
                      </span>
                      {hoveredSyscallUrl ? (
                        <a
                          className="source-link syscall-preview-loc"
                          href={hoveredSyscallUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          onClick={(e) => e.stopPropagation()}
                          title={`Open ${hoveredSyscall.def_file}:${hoveredSyscall.def_line} in ${providerLabel}`}
                        >
                          <span>
                            {hoveredSyscall.def_file}:{hoveredSyscall.def_line}
                          </span>
                          <ExternalLink size={10} />
                        </a>
                      ) : (
                        <span className="syscall-preview-loc">
                          {hoveredSyscall.def_file}:{hoveredSyscall.def_line}
                        </span>
                      )}
                    </div>
                    <div className="syscall-preview-summary">
                      {hoveredSyscall.summary ||
                        cleanDocSummary(hoveredSyscall.doc_comment, hoveredSyscall.name) ||
                        "Kernel syscall interacting with this struct."}
                    </div>
                    {hoveredSyscall.reason && (
                      <div className="syscall-preview-reason">
                        Role on {st.name}: {hoveredSyscall.reason}
                      </div>
                    )}
                    <div className="syscall-preview-sig">
                      {hoveredSyscall.signature}
                    </div>
                  </div>
                )}
              </div>
            )}

            <div className="section-card">
              <div className="section-heading" style={{ marginBottom: 8 }}>
                <span>Kernel Functions</span>
                <input
                  className="form-input"
                  style={{ width: 165, padding: "4px 8px", fontSize: 11 }}
                  placeholder="Filter name/sig..."
                  value={fnFilter}
                  onChange={(e) => setFnFilter(e.target.value)}
                />
              </div>

              <div className="vis-pills-row">
                <button
                  className={`vis-pill ${effectiveVis === "public" ? "active" : ""}`}
                  onClick={() => setVisFilter("public")}
                  title="Header-declared API functions (excludes static .c helpers)"
                >
                  Public API ({publicCount})
                </button>
                <button
                  className={`vis-pill ${effectiveVis === "header" ? "active" : ""}`}
                  onClick={() => setVisFilter("header")}
                  title="Header API + static inline helpers"
                >
                  + Inline ({headerCount})
                </button>
                <button
                  className={`vis-pill ${effectiveVis === "all" ? "active" : ""}`}
                  onClick={() => setVisFilter("all")}
                  title="Include internal static .c helpers"
                >
                  All ({allCount})
                </button>
              </div>

              <div className="tabs-row">
                {ROLE_TABS.map((t) => {
                  const count = filteredByVis(t.key).length;
                  return (
                    <button
                      key={t.key}
                      className={`tab-btn ${activeRole === t.key ? "active" : ""}`}
                      onClick={() => setActiveRole(t.key)}
                    >
                      <span>{t.label}</span>
                      <span style={{ opacity: 0.72 }}>({count})</span>
                    </button>
                  );
                })}
              </div>

              <div className="fn-list">
                {currentFns.length === 0 ? (
                  <div style={{ color: "var(--text-muted)", fontSize: 12, padding: 8 }}>
                    No functions in "{activeRole}" for this API scope.
                  </div>
                ) : (
                  currentFns.slice(0, 80).map((fn, idx) => {
                    const summary = cleanDocSummary(
                      fn.def_comment || fn.decl_comment,
                      fn.name
                    );
                    const filePath = fn.def_file || fn.decl_file;
                    const lineNum = fn.def_line ?? fn.decl_line;
                    const fnUrl = buildSourceUrl(
                      filePath,
                      lineNum,
                      sourceProvider,
                      repoMeta
                    );
                    const locLabel = `${basename(filePath)}${
                      lineNum ? `:${lineNum}` : ""
                    }`;
                    return (
                      <div
                        key={`${fn.id}-${fn.role}-${idx}`}
                        role="button"
                        tabIndex={0}
                        className="fn-item"
                        onClick={() => onOpenFunction(fn.id)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onOpenFunction(fn.id);
                          }
                        }}
                      >
                        <div className="fn-item-top">
                          <span className="fn-item-name">
                            <span>{fn.name}()</span>
                            {activeRole === "takes" && fn.is_const === 1 && (
                              <span className="const-chip" title="Read-only const parameter">
                                <Lock size={9} />
                                const
                              </span>
                            )}
                          </span>
                          <span className="fn-item-loc">
                            {fn.has_source && (
                              <span title="C body stored" style={{ display: "inline-flex" }}>
                                <Code2 size={11} color="#22c55e" />
                              </span>
                            )}
                            {fnUrl ? (
                              <a
                                className="source-link subtle"
                                href={fnUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                title={`Open ${filePath}${lineNum ? `:${lineNum}` : ""} in ${providerLabel}`}
                              >
                                <span>{locLabel}</span>
                                <ExternalLink size={9.5} />
                              </a>
                            ) : (
                              <span>{locLabel}</span>
                            )}
                          </span>
                        </div>
                        {summary && <div className="fn-item-doc">{summary}</div>}
                        <div className="fn-item-sig">{fn.signature}</div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </>
        )}

        {st && detail && activeTab === "docs" && (
          <>
            <div className="section-card">
              <div className="section-heading">
                <span>Verification Checks</span>
              </div>
              {detail.verifications.length > 0 ? (
                <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                  {detail.verifications.slice(0, 5).map((v) => (
                    <div key={v.id} style={{ fontSize: 11.5, color: "var(--text-primary)" }}>
                      <strong style={{ color: "var(--text-secondary)" }}>
                        {v.check_kind}:
                      </strong>{" "}
                      {v.details}
                    </div>
                  ))}
                </div>
              ) : (
                <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                  No DWARF or round-trip check records for this struct.
                </div>
              )}
            </div>

            {st.raw_comment && (
              <div className="section-card">
                <div className="section-heading">
                  <span>Kernel-Doc / Source Comment</span>
                </div>
                <pre className="comment-block">{st.raw_comment}</pre>
              </div>
            )}

            <div className="section-card">
              <div className="section-heading">
                <span>C Definition</span>
              </div>
              <CodeBlock
                code={st.source_code || ""}
                startLine={st.defining_line}
                endLine={st.end_line}
                filePath={st.defining_file}
                sourceProvider={sourceProvider}
                repoMeta={repoMeta}
                defaultMaxHeight={480}
                emptyMessage="Forward declaration only."
              />
            </div>
          </>
        )}

        {st && detail && activeTab === "fields" && (
          <div className="section-card">
            <div className="section-heading">
              <span>Struct Layout</span>
              <input
                className="form-input"
                style={{ width: 165, padding: "4px 8px", fontSize: 11 }}
                placeholder="Filter fields..."
                value={fieldFilter}
                onChange={(e) => setFieldFilter(e.target.value)}
              />
            </div>

            <div className="fields-table">
              {visibleFields.map((f) => (
                <div key={f.id} className="fields-table-row">
                  <span className="field-off">{formatOffset(f.offset_bits)}</span>
                  <span className="field-col-name" title={f.dot_path}>
                    {f.dot_path}
                  </span>
                  <span className="field-col-type" title={f.type_spelling}>
                    {f.type_spelling}
                  </span>
                  {f.target_struct_id ? (
                    <button
                      className="secondary-btn"
                      style={{ padding: "2px 6px", fontSize: 10.5 }}
                      onClick={() => onSelectStructById(f.target_struct_id!)}
                      title={`Inspect ${f.target_struct_name}`}
                    >
                      <span>{f.target_struct_name}</span>
                      <ArrowRight size={10} />
                    </button>
                  ) : (
                    <span style={{ width: 1 }} />
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {st && detail && activeTab === "overlays" && (
          <>
            <div className="section-card">
              <div className="section-heading">
                <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                  <PlusCircle size={13} />
                  Add Semantic / container_of Link
                </span>
              </div>
              <form className="form-grid" onSubmit={handleSubmitOverlay}>
                <input
                  className="form-input"
                  placeholder="Field on this struct (e.g. mmlist)"
                  value={fromField}
                  onChange={(e) => setFromField(e.target.value)}
                />
                <input
                  className="form-input"
                  placeholder="Target struct (e.g. mm_struct)"
                  value={toStruct}
                  onChange={(e) => setToStruct(e.target.value)}
                  required
                />
                <div style={{ display: "flex", gap: 6 }}>
                  <select
                    className="form-input"
                    value={edgeKind}
                    onChange={(e) => setEdgeKind(e.target.value)}
                  >
                    <option value="list_head">list_head (container_of)</option>
                    <option value="rb_node">rb_node</option>
                    <option value="manual">manual relation</option>
                  </select>
                  <input
                    className="form-input"
                    placeholder="Label / explanation"
                    value={edgeLabel}
                    onChange={(e) => setEdgeLabel(e.target.value)}
                  />
                </div>
                <button
                  className="primary-btn"
                  type="submit"
                  disabled={savingOverlay}
                >
                  {savingOverlay ? "Saving..." : "Save Overlay Link"}
                </button>
              </form>
            </div>

            <div className="section-card">
              <div className="section-heading">
                <span>Struct Summary Note</span>
              </div>
              <form className="form-grid" onSubmit={handleSaveNote}>
                <textarea
                  className="form-input"
                  rows={4}
                  placeholder="Human explanation of this struct's role..."
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                />
                <button
                  className="secondary-btn"
                  type="submit"
                  disabled={savingOverlay}
                >
                  Save Note to YAML
                </button>
              </form>
            </div>

            {overlayMsg && (
              <div style={{ fontSize: 11.5, color: "#22c55e" }}>{overlayMsg}</div>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
