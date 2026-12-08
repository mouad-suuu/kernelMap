import { useEffect } from "react";
import { Code2, ExternalLink, FileCode2, Link2, X } from "lucide-react";
import type { FunctionDetailResponse } from "../types/graph";
import {
  buildSourceUrl,
  getProviderLabel,
  type SourceLinkProvider,
  type SourceRepoMeta,
} from "../utils/sourceLinks";
import { CodeBlock } from "./CodeBlock";

interface FunctionModalProps {
  detail: FunctionDetailResponse | null;
  loading: boolean;
  sourceProvider: SourceLinkProvider;
  repoMeta?: SourceRepoMeta;
  onClose: () => void;
  onSelectStruct: (structId: number) => void;
}

export function FunctionModal({
  detail,
  loading,
  sourceProvider,
  repoMeta,
  onClose,
  onSelectStruct,
}: FunctionModalProps) {
  useEffect(() => {
    if (!detail && !loading) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [detail, loading, onClose]);

  if (!detail && !loading) return null;

  const fn = detail?.function;
  const providerLabel = getProviderLabel(sourceProvider, repoMeta?.repoCommit);
  const declUrl = fn
    ? buildSourceUrl(fn.decl_file, fn.decl_line, sourceProvider, repoMeta)
    : null;
  const defUrl = fn
    ? buildSourceUrl(fn.def_file, fn.def_line, sourceProvider, repoMeta)
    : null;
  const codeFile = fn?.def_file || fn?.decl_file || "";
  const codeStart = fn?.def_file ? fn.def_line : fn?.decl_line;
  const codeEnd = fn?.def_file ? fn.def_end_line : null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label={fn ? fn.name : "Function details"}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="inspector-header">
          <div style={{ minWidth: 0 }}>
            <h3 className="inspector-title">
              {fn ? `${fn.name}()` : "Loading function..."}
            </h3>
            {fn && <div className="inspector-subtitle">{fn.signature}</div>}
          </div>
          <button className="icon-btn" onClick={onClose} title="Close (Esc)">
            <X size={16} />
          </button>
        </div>

        <div className="inspector-body">
          {loading && !detail && (
            <div style={{ color: "var(--text-secondary)" }}>
              Loading function source...
            </div>
          )}

          {detail && fn && (
            <>
              <div className="section-card">
                <div className="section-heading">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <FileCode2 size={13} />
                    Source Locations &amp; Provenance
                  </span>
                  <div style={{ display: "inline-flex", gap: 6 }}>
                    {fn.visibility && (
                      <span className="badge-neutral">{fn.visibility}</span>
                    )}
                    {fn.source_origin === "source_lookup" && (
                      <span className="badge-verified">resolved from .c</span>
                    )}
                    {fn.is_static_inline === 1 && (
                      <span className="badge-neutral">static inline</span>
                    )}
                  </div>
                </div>
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    gap: 5,
                    fontFamily: "var(--mono)",
                    fontSize: 11.5,
                  }}
                >
                  {fn.decl_file && (
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <span style={{ color: "var(--text-secondary)" }}>Header Decl:</span>
                      {declUrl ? (
                        <a
                          className="source-link"
                          href={declUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={`Open declaration in ${providerLabel}`}
                        >
                          <span>
                            {fn.decl_file}
                            {fn.decl_line ? `:${fn.decl_line}` : ""}
                          </span>
                          <ExternalLink size={11} />
                        </a>
                      ) : (
                        <span>
                          {fn.decl_file}
                          {fn.decl_line ? `:${fn.decl_line}` : ""}
                        </span>
                      )}
                    </div>
                  )}
                  {fn.def_file && (
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <span style={{ color: "var(--text-secondary)" }}>Definition:</span>
                      {defUrl ? (
                        <a
                          className="source-link"
                          href={defUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={`Open definition in ${providerLabel}`}
                        >
                          <span>
                            {fn.def_file}
                            {fn.def_line ? `:${fn.def_line}` : ""}
                            {fn.def_end_line ? `-${fn.def_end_line}` : ""}
                          </span>
                          <ExternalLink size={11} />
                        </a>
                      ) : (
                        <span>
                          {fn.def_file}
                          {fn.def_line ? `:${fn.def_line}` : ""}
                          {fn.def_end_line ? `-${fn.def_end_line}` : ""}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>

              {(fn.def_comment || fn.decl_comment) && (
                <div className="section-card">
                  <div className="section-heading">Documentation / Comments</div>
                  <pre className="comment-block">
                    {fn.def_comment || fn.decl_comment}
                  </pre>
                </div>
              )}

              <div className="section-card">
                <div className="section-heading">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <Link2 size={13} />
                    Linked Struct Roles ({detail.linked_structs.length})
                  </span>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {detail.linked_structs.map((ls, i) => (
                    <button
                      key={`${ls.struct_id}-${ls.role}-${i}`}
                      className="secondary-btn"
                      onClick={() => {
                        onSelectStruct(ls.struct_id);
                        onClose();
                      }}
                    >
                      <span style={{ color: "#f59e0b", fontWeight: 700 }}>
                        {ls.role}
                      </span>
                      <span>{ls.struct_name}</span>
                      {ls.is_const === 1 && (
                        <span style={{ color: "var(--text-muted)", fontSize: 10 }}>
                          const
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              </div>

              <div className="section-card">
                <div className="section-heading">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <Code2 size={13} />
                    C Source Implementation
                  </span>
                </div>
                <CodeBlock
                  code={fn.source_code || ""}
                  startLine={codeStart}
                  endLine={codeEnd}
                  filePath={codeFile}
                  sourceProvider={sourceProvider}
                  repoMeta={repoMeta}
                  defaultMaxHeight={420}
                  emptyMessage="Only a header declaration was found (definition lives outside the scanned core directories)."
                />
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
