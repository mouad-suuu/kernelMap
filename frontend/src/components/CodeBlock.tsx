import { useEffect, useMemo, useState } from "react";
import { Check, Copy, ExternalLink, Maximize2, Minimize2 } from "lucide-react";
import { highlightCLines } from "../utils/cHighlight";
import {
  buildSourceUrl,
  getProviderLabel,
  type SourceLinkProvider,
  type SourceRepoMeta,
} from "../utils/sourceLinks";

interface CodeBlockProps {
  code: string;
  startLine?: number | null;
  endLine?: number | null;
  filePath?: string | null;
  sourceProvider: SourceLinkProvider;
  repoMeta?: SourceRepoMeta;
  defaultMaxHeight?: number;
  emptyMessage?: string;
}

export function CodeBlock({
  code,
  startLine,
  endLine,
  filePath,
  sourceProvider,
  repoMeta,
  defaultMaxHeight = 400,
  emptyMessage = "No source available.",
}: CodeBlockProps) {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    setCopied(false);
  }, [code]);

  const lines = useMemo(() => (code ? highlightCLines(code) : []), [code]);
  const baseLine = startLine && startLine > 0 ? startLine : 1;
  const computedEnd =
    endLine && endLine >= baseLine ? endLine : baseLine + Math.max(lines.length - 1, 0);

  const headerUrl = buildSourceUrl(filePath, baseLine, sourceProvider, repoMeta);
  const providerLabel = getProviderLabel(sourceProvider, repoMeta?.repoCommit);
  const locationText = filePath
    ? startLine && startLine > 0
      ? computedEnd > baseLine
        ? `${filePath}:L${baseLine}-L${computedEnd}`
        : `${filePath}:L${baseLine}`
      : filePath
    : "C Source";

  const handleCopy = async () => {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      try {
        const ta = document.createElement("textarea");
        ta.value = code;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        setCopied(true);
      } catch {
        setCopied(false);
      }
    }
    window.setTimeout(() => setCopied(false), 1600);
  };

  if (!code) {
    return (
      <div className="code-viewer-empty">
        {emptyMessage}
      </div>
    );
  }

  const canExpand = lines.length > 14;

  return (
    <div className="code-viewer">
      <div className="code-viewer-header">
        <div className="code-viewer-meta">
          {headerUrl ? (
            <a
              className="source-link"
              href={headerUrl}
              target="_blank"
              rel="noopener noreferrer"
              title={`Open in ${providerLabel}`}
            >
              <span>{locationText}</span>
              <ExternalLink size={11} />
            </a>
          ) : (
            <span className="code-viewer-path">{locationText}</span>
          )}
          <span className="code-viewer-lines">{lines.length} lines</span>
        </div>

        <div className="code-viewer-actions">
          <button
            type="button"
            className="code-action-btn"
            onClick={() => void handleCopy()}
            title="Copy source code"
          >
            {copied ? <Check size={11} color="#22c55e" /> : <Copy size={11} />}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>
          {canExpand && (
            <button
              type="button"
              className="code-action-btn"
              onClick={() => setExpanded((v) => !v)}
              title={expanded ? "Collapse height" : "Expand height"}
            >
              {expanded ? <Minimize2 size={11} /> : <Maximize2 size={11} />}
              <span>{expanded ? "Collapse" : "Expand"}</span>
            </button>
          )}
        </div>
      </div>

      <div
        className="code-viewer-body"
        style={{ maxHeight: expanded ? "72vh" : `${defaultMaxHeight}px` }}
      >
        <div className="code-lines-wrap">
          {lines.map((lineNodes, idx) => {
            const lineNo = baseLine + idx;
            const lineUrl = filePath
              ? buildSourceUrl(filePath, lineNo, sourceProvider, repoMeta)
              : null;
            return (
              <div key={lineNo} className="code-line">
                {lineUrl ? (
                  <a
                    className="code-gutter code-gutter-link"
                    href={lineUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    title={`Open line ${lineNo} in ${providerLabel}`}
                  >
                    {lineNo}
                  </a>
                ) : (
                  <span className="code-gutter">{lineNo}</span>
                )}
                <code className="code-content">
                  {lineNodes.length > 0 ? lineNodes : "\u00a0"}
                </code>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
