import { useEffect } from "react";
import { Code2, ExternalLink, FileCode2, Link2, Terminal, X } from "lucide-react";
import type { SyscallDetailResponse } from "../types/graph";
import {
  buildSourceUrl,
  getProviderLabel,
  type SourceLinkProvider,
  type SourceRepoMeta,
} from "../utils/sourceLinks";
import { CodeBlock } from "./CodeBlock";

interface SyscallModalProps {
  detail: SyscallDetailResponse | null;
  loading: boolean;
  sourceProvider: SourceLinkProvider;
  repoMeta?: SourceRepoMeta;
  onClose: () => void;
  onSelectStruct: (structId: number) => void;
}

export function SyscallModal({
  detail,
  loading,
  sourceProvider,
  repoMeta,
  onClose,
  onSelectStruct,
}: SyscallModalProps) {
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

  const sc = detail?.syscall;
  const providerLabel = getProviderLabel(sourceProvider, repoMeta?.repoCommit);
  const defUrl = sc
    ? buildSourceUrl(sc.def_file, sc.def_line, sourceProvider, repoMeta)
    : null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label={sc ? `Syscall ${sc.name}` : "Syscall details"}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="inspector-header">
          <div style={{ minWidth: 0 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Terminal size={15} color="#f59e0b" />
              <h3 className="inspector-title">
                {sc ? `${sc.name}()` : "Loading syscall..."}
              </h3>
              <span className="badge-syscall">syscall</span>
            </div>
            {sc && <div className="inspector-subtitle">{sc.signature}</div>}
          </div>
          <button className="icon-btn" onClick={onClose} title="Close (Esc)">
            <X size={16} />
          </button>
        </div>

        <div className="inspector-body">
          {loading && !detail && (
            <div style={{ color: "var(--text-secondary)" }}>
              Loading syscall definition...
            </div>
          )}

          {detail && sc && (
            <>
              <div className="section-card">
                <div className="section-heading">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <FileCode2 size={13} />
                    Definition Location
                  </span>
                </div>
                <div style={{ fontFamily: "var(--mono)", fontSize: 11.5 }}>
                  {defUrl ? (
                    <a
                      className="source-link"
                      href={defUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      title={`Open syscall definition in ${providerLabel}`}
                    >
                      <span>
                        {sc.def_file}:{sc.def_line}-{sc.def_end_line}
                      </span>
                      <ExternalLink size={11} />
                    </a>
                  ) : (
                    <span>
                      {sc.def_file}:{sc.def_line}-{sc.def_end_line}
                    </span>
                  )}
                </div>
                {sc.summary && (
                  <div
                    style={{
                      marginTop: 8,
                      color: "var(--text-primary)",
                      fontSize: 12.5,
                      lineHeight: 1.45,
                    }}
                  >
                    {sc.summary}
                  </div>
                )}
              </div>

              {sc.doc_comment && (
                <div className="section-card">
                  <div className="section-heading">Source Comment</div>
                  <pre className="comment-block">{sc.doc_comment}</pre>
                </div>
              )}

              <div className="section-card">
                <div className="section-heading">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <Link2 size={13} />
                    Affected Structs ({detail.linked_structs.length})
                  </span>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {detail.linked_structs.map((ls) => (
                    <button
                      key={ls.struct_id}
                      className="secondary-btn"
                      onClick={() => {
                        onSelectStruct(ls.struct_id);
                        onClose();
                      }}
                      title={ls.reason}
                    >
                      <span style={{ fontWeight: 700 }}>{ls.struct_name}</span>
                      <span style={{ color: "var(--text-muted)", fontSize: 10.5 }}>
                        — {ls.reason}
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="section-card">
                <div className="section-heading">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <Code2 size={13} />
                    SYSCALL_DEFINE Implementation
                  </span>
                </div>
                <CodeBlock
                  code={sc.source_code || ""}
                  startLine={sc.def_line}
                  endLine={sc.def_end_line}
                  filePath={sc.def_file}
                  sourceProvider={sourceProvider}
                  repoMeta={repoMeta}
                  defaultMaxHeight={420}
                />
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
