import { useEffect } from "react";
import {
  Compass,
  Cpu,
  Database,
  ExternalLink,
  FileCode2,
  GitBranch,
  Github,
  Layers,
  MousePointerClick,
  ShieldCheck,
  Sparkles,
  Star,
  Terminal,
  X,
} from "lucide-react";
import type { MetaResponse } from "../types/graph";
import { KERNELMAP_REPO_URL } from "../utils/sourceLinks";

interface AboutModalProps {
  open: boolean;
  meta: MetaResponse | null;
  onClose: () => void;
}

const PIPELINE_STEPS = [
  {
    step: 1,
    icon: Terminal,
    title: "Scoped Linux Build & compile_commands.json",
    description:
      "Shallow-clones the Linux kernel, compiles core mm/ and VFS fs/*.o targets with DWARF debug info (-g) via Clang/Kbuild (filtering out drivers/), and generates compile_commands.json with exact compiler flags per translation unit.",
  },
  {
    step: 2,
    icon: Cpu,
    title: "Header-First Clang AST Indexing",
    description:
      "Uses libclang to parse each translation unit, deduplicates types across TUs by Clang USR, filters macro/tracepoint noise, flattens anonymous structs/unions with exact bit offsets, and classifies function lifecycle roles (returns, initializes, takes, destroys) and API visibility.",
  },
  {
    step: 3,
    icon: FileCode2,
    title: "Pass 2 .c Resolver & SYSCALL_DEFINE* Extraction",
    description:
      "Scans kernel .c subsystem sources to attach full implementations and kernel-doc comments to header-declared APIs, and extracts SYSCALL_DEFINE0..6 entry points across mm/, fs/, kernel/, ipc/, net/, security/, block/, and io_uring/.",
  },
  {
    step: 4,
    icon: Database,
    title: "SQLite + FTS5 + Curated Semantic Overlays",
    description:
      "Stores structs, fields, edges, functions, and syscalls in a fast SQLite + FTS5 database, layered with name-keyed YAML overlays (overlays/linux-core.yaml) that capture intrusive list_head / rb_node / container_of links static C types alone cannot express.",
  },
  {
    step: 5,
    icon: ShieldCheck,
    title: "Independent DWARF / BTF & Source Verification",
    description:
      "Cross-checks indexed struct sizes and field byte offsets against compiled ELF .o DWARF records (pyelftools), optional kernel BTF (bpftool), and on-disk source slices — marking confirmed structs with the green verified badge.",
  },
];

const EXPLORE_TIPS = [
  {
    icon: Layers,
    title: "12 OS Control Block Views",
    description:
      "Switch between PCB, Thread, Namespaces, Memory, VFS, Network, and 6 more under More, or search any struct, function, or syscall in the top bar.",
  },
  {
    icon: MousePointerClick,
    title: "Inspect & Trace Links",
    description:
      "Click any struct table to inspect functions, kernel-doc comments, C source, fields, and syscalls; double-click a struct to re-seed the graph; click any edge to focus and jump between endpoints.",
  },
  {
    icon: GitBranch,
    title: "Depth & Boundary Stop-Lists",
    description:
      "Adjust graph hops (0, 1, 2) or click boundary chips (list_head, spinlock_t, atomic_t) to reveal lower-level kernel plumbing on demand.",
  },
  {
    icon: ExternalLink,
    title: "Direct Linux Source Links",
    description:
      "Toggle Elixir / GitHub in the top bar — every file path and code line number jumps straight to upstream Linux source (and the indexer works on any C codebase with compile_commands.json).",
  },
];

export function AboutModal({ open, meta, onClose }: AboutModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const structsCount = meta?.counts?.structs ?? 0;
  const fieldsCount = meta?.counts?.fields ?? 0;
  const edgesCount = meta?.counts?.struct_edges ?? 0;
  const functionsCount = meta?.counts?.functions ?? 0;
  const syscallsCount = meta?.counts?.syscalls ?? 0;
  const verifiedCount = meta?.verification?.structs?.verified ?? 0;
  const mismatchCount = meta?.verification?.structs?.mismatch ?? 0;
  const snapshot = meta?.snapshot ?? null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card about-modal-card"
        role="dialog"
        aria-modal="true"
        aria-label="About kernelMap"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="inspector-header">
          <div style={{ display: "flex", alignItems: "center", gap: 11, minWidth: 0 }}>
            <img src="/logo.png" alt="kernelMap logo" className="about-modal-logo" />
            <div style={{ minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <h3 className="inspector-title">kernelMap</h3>
                <span className="badge-verified">
                  <Sparkles size={11} />
                  Linux Source-Backed ERD
                </span>
              </div>
              <div className="inspector-subtitle">
                Struct-centric C &amp; Linux kernel explorer, knowledge base, and DWARF/BTF verifier
              </div>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            title="Close (Esc)"
            aria-label="Close about dialog"
          >
            <X size={16} />
          </button>
        </div>

        <div className="inspector-body">
          <div className="section-card">
            <div className="section-heading">
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Compass size={13} />
                What is kernelMap?
              </span>
            </div>
            <p className="about-intro-text">
              <strong>kernelMap</strong> turns real C and Linux kernel source code into an
              interactive SQL-style entity-relationship diagram — mapping OS control blocks (
              <code>task_struct</code>, <code>mm_struct</code>, <code>inode</code>,{" "}
              <code>sk_buff</code>, and more) across pointers, embedded structs, intrusive{" "}
              <code>list_head</code> / <code>rb_node</code> containers, lifecycle functions, and{" "}
              <code>SYSCALL_DEFINE*</code> entry points, with every layout and source slice linked
              back to upstream kernel files.
            </p>

            <div className="about-metrics-grid">
              <div className="about-metric-card">
                <span className="about-metric-label">Structs &amp; Unions</span>
                <span className="about-metric-value">{structsCount.toLocaleString()}</span>
                <span className="about-metric-sub">{fieldsCount.toLocaleString()} fields</span>
              </div>
              <div className="about-metric-card">
                <span className="about-metric-label">Struct Links</span>
                <span className="about-metric-value">{edgesCount.toLocaleString()}</span>
                <span className="about-metric-sub">pointers, embedded &amp; overlays</span>
              </div>
              <div className="about-metric-card">
                <span className="about-metric-label">Functions &amp; Syscalls</span>
                <span className="about-metric-value">{functionsCount.toLocaleString()}</span>
                <span className="about-metric-sub">{syscallsCount.toLocaleString()} syscalls</span>
              </div>
              <div className="about-metric-card">
                <span className="about-metric-label">DWARF Verified</span>
                <span
                  className="about-metric-value"
                  style={{ color: mismatchCount > 0 ? "var(--mismatch)" : "var(--verified)" }}
                >
                  {verifiedCount.toLocaleString()}
                </span>
                <span className="about-metric-sub">
                  {mismatchCount > 0 ? `${mismatchCount} mismatches` : "0 mismatches"}
                </span>
              </div>
            </div>

            {snapshot && (
              <div className="about-snapshot-line">
                <span>
                  Snapshot: <strong>{snapshot.repo_name}</strong>
                  {snapshot.repo_commit ? ` @ ${snapshot.repo_commit}` : ""}
                </span>
                {snapshot.arch && <span>Arch: {snapshot.arch}</span>}
                {snapshot.compiler_version && <span>Compiler: {snapshot.compiler_version}</span>}
              </div>
            )}
          </div>

          <div className="section-card">
            <div className="section-heading">
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Cpu size={13} />
                How It&apos;s Built on the Linux Source Code
              </span>
            </div>
            <div className="about-pipeline">
              {PIPELINE_STEPS.map((item) => {
                const Icon = item.icon;
                return (
                  <div key={item.step} className="about-step">
                    <div className="about-step-num" aria-hidden="true">
                      {item.step}
                    </div>
                    <div className="about-step-body">
                      <div className="about-step-title">
                        <Icon size={13} className="about-step-icon" />
                        <span>{item.title}</span>
                      </div>
                      <p className="about-step-desc">{item.description}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="section-card">
            <div className="section-heading">
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <MousePointerClick size={13} />
                How to Explore
              </span>
            </div>
            <div className="about-tips-grid">
              {EXPLORE_TIPS.map((tip) => {
                const Icon = tip.icon;
                return (
                  <div key={tip.title} className="about-tip-card">
                    <div className="about-tip-title">
                      <Icon size={13} className="about-step-icon" />
                      <span>{tip.title}</span>
                    </div>
                    <p className="about-tip-desc">{tip.description}</p>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        <div className="about-modal-footer">
          <a
            className="repo-star-btn"
            href={KERNELMAP_REPO_URL}
            target="_blank"
            rel="noopener noreferrer"
            title="View kernelMap source on GitHub and give it a star"
          >
            <Github size={13} />
            <span>View Source &amp; Star on GitHub</span>
            <Star size={12} className="repo-star-icon" />
          </a>
          <button type="button" className="primary-btn" onClick={onClose}>
            Start Exploring
          </button>
        </div>
      </div>
    </div>
  );
}
