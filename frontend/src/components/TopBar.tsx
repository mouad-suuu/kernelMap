import { useEffect, useRef, useState } from "react";
import {
  Boxes,
  Check,
  CheckCircle2,
  ChevronDown,
  Cpu,
  ExternalLink,
  Eye,
  EyeOff,
  FileCode2,
  FolderTree,
  GitFork,
  Github,
  Grid2x2,
  HardDrive,
  Layers,
  MemoryStick,
  Network,
  Radio,
  Search,
  Shield,
  ShieldAlert,
  Sparkles,
  Star,
  Tag,
  Terminal,
} from "lucide-react";
import { searchSymbols } from "../api/client";
import type { MetaResponse, SearchResponse } from "../types/graph";
import {
  KERNELMAP_REPO_URL,
  getProviderLabel,
  type SourceLinkProvider,
} from "../utils/sourceLinks";

export type ControlBlockIcon =
  | "pcb"
  | "thread"
  | "ns"
  | "mm"
  | "vfs"
  | "net"
  | "fd"
  | "blk"
  | "cgroup"
  | "slab"
  | "signal"
  | "sec";

export interface ControlBlockPreset {
  id: string;
  label: string;
  description: string;
  seed: string;
  depth: number;
  icon: ControlBlockIcon;
  primary?: boolean;
}

export const CONTROL_BLOCK_PRESETS: ControlBlockPreset[] = [
  {
    id: "pcb",
    label: "PCB",
    description: "task_struct and its attached process descriptors (mm, files, cred, nsproxy)",
    seed: "task_struct,signal_struct,sighand_struct,cred,files_struct,fs_struct,mm_struct,nsproxy,pid",
    depth: 0,
    icon: "pcb",
    primary: true,
  },
  {
    id: "thread",
    label: "Thread",
    description: "Per-thread CPU state, registers, thread_info, and scheduler entities",
    seed: "task_struct,thread_info,thread_struct,pt_regs,sched_entity,sched_rt_entity,sched_dl_entity",
    depth: 0,
    icon: "thread",
    primary: true,
  },
  {
    id: "namespaces",
    label: "Namespaces",
    description: "nsproxy container isolation across mount, pid, user, uts, net, and cgroup",
    seed: "nsproxy,mnt_namespace,pid_namespace,user_namespace,uts_namespace,cgroup_namespace,net,ns_common",
    depth: 0,
    icon: "ns",
    primary: true,
  },
  {
    id: "memory",
    label: "Memory",
    description: "Virtual address space (mm_struct, VMAs) to physical folios, pages, and SLUB",
    seed: "mm_struct,vm_area_struct,folio,page,address_space,kmem_cache",
    depth: 0,
    icon: "mm",
    primary: true,
  },
  {
    id: "vfs",
    label: "VFS",
    description: "Virtual File System hierarchy: file, path, dentry, inode, and mounts",
    seed: "file,path,dentry,inode,super_block,vfsmount,mount",
    depth: 0,
    icon: "vfs",
    primary: true,
  },
  {
    id: "network",
    label: "Network",
    description: "Networking stack: net namespace, net_device, sk_buff, socket, sock, and routing",
    seed: "net,net_device,sk_buff,sock,socket,proto,proto_ops,napi_struct,dst_entry,neighbour",
    depth: 0,
    icon: "net",
    primary: true,
  },
  {
    id: "fd-table",
    label: "FD Table",
    description: "Per-process file descriptor array (files_struct, fdtable) to open struct file",
    seed: "files_struct,fdtable,file,fs_struct,path",
    depth: 0,
    icon: "fd",
  },
  {
    id: "block-io",
    label: "Block I/O",
    description: "Block layer submissions (bio, bio_vec), disks, request queues, and writeback",
    seed: "bio,bvec_iter,bio_vec,block_device,gendisk,request_queue,backing_dev_info,bdi_writeback",
    depth: 0,
    icon: "blk",
  },
  {
    id: "cgroups",
    label: "Cgroups",
    description: "Control group hierarchy, controller css_set bindings, and namespaces",
    seed: "cgroup,cgroup_subsys_state,css_set,cgroup_root,cgroup_namespace,task_struct",
    depth: 0,
    icon: "cgroup",
  },
  {
    id: "slab-zones",
    label: "Slab & Zones",
    description: "NUMA pglist_data nodes, memory zones, reclaim LRU lists, and slab pages",
    seed: "pglist_data,zone,lruvec,folio,page,kmem_cache,slab",
    depth: 0,
    icon: "slab",
  },
  {
    id: "signals",
    label: "Signals",
    description: "Process signal dispositions, handlers (sighand_struct), and pending queues",
    seed: "task_struct,signal_struct,sighand_struct,sigpending,k_sigaction",
    depth: 0,
    icon: "signal",
  },
  {
    id: "security",
    label: "Security",
    description: "Credentials, UID/user_struct accounting, keyrings, and user namespaces",
    seed: "task_struct,cred,user_struct,user_namespace,group_info,key,ucounts",
    depth: 0,
    icon: "sec",
  },
];

function PresetIcon({ kind }: { kind: ControlBlockIcon }) {
  switch (kind) {
    case "pcb":
      return <Cpu size={12} />;
    case "thread":
      return <GitFork size={12} />;
    case "ns":
      return <Layers size={12} />;
    case "mm":
      return <MemoryStick size={12} />;
    case "vfs":
      return <FolderTree size={12} />;
    case "net":
      return <Network size={12} />;
    case "fd":
      return <FileCode2 size={12} />;
    case "blk":
      return <HardDrive size={12} />;
    case "cgroup":
      return <Boxes size={12} />;
    case "slab":
      return <Grid2x2 size={12} />;
    case "signal":
      return <Radio size={12} />;
    case "sec":
      return <Shield size={12} />;
  }
}

interface TopBarProps {
  meta: MetaResponse | null;
  seed: string;
  depth: number;
  direction: string;
  hidePlumbing: boolean;
  showAllLabels: boolean;
  sourceProvider: SourceLinkProvider;
  onSelectPreset: (preset: ControlBlockPreset) => void;
  onSelectSeed: (seedName: string) => void;
  onOpenFunction: (functionId: number) => void;
  onOpenSyscall: (syscallId: number) => void;
  onDepthChange: (depth: number) => void;
  onDirectionChange: (dir: string) => void;
  onTogglePlumbing: () => void;
  onToggleLabels: () => void;
  onToggleSourceProvider: () => void;
  onOpenAbout: () => void;
}

export function TopBar({
  meta,
  seed,
  depth,
  direction,
  hidePlumbing,
  showAllLabels,
  sourceProvider,
  onSelectPreset,
  onSelectSeed,
  onOpenFunction,
  onOpenSyscall,
  onDepthChange,
  onDirectionChange,
  onTogglePlumbing,
  onToggleLabels,
  onToggleSourceProvider,
  onOpenAbout,
}: TopBarProps) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [open, setOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);
  const moreRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults(null);
      return;
    }
    const timer = window.setTimeout(() => {
      searchSymbols(trimmed, 10)
        .then((res) => {
          setResults(res);
          setOpen(true);
        })
        .catch(() => {
          setResults(null);
        });
    }, 180);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (boxRef.current && !boxRef.current.contains(target)) {
        setOpen(false);
      }
      if (moreRef.current && !moreRef.current.contains(target)) {
        setMoreOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        setMoreOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  const primaryPresets = CONTROL_BLOCK_PRESETS.filter((p) => p.primary);
  const secondaryPresets = CONTROL_BLOCK_PRESETS.filter((p) => !p.primary);
  const activeSecondary = secondaryPresets.find(
    (p) => seed === p.seed && depth === p.depth
  );

  const verifiedCount = meta?.verification?.structs?.verified ?? 0;
  const mismatchCount = meta?.verification?.structs?.mismatch ?? 0;
  const syscallsFound = results?.syscalls ?? [];
  const repoCommit = meta?.snapshot?.repo_commit;
  const providerLabel = getProviderLabel(sourceProvider, repoCommit);

  return (
    <header className="topbar">
      <button
        type="button"
        className="brand brand-btn"
        onClick={() => onSelectPreset(CONTROL_BLOCK_PRESETS.find((p) => p.id === "memory")!)}
        title="kernelMap — Reset to Memory Control Block view"
      >
        <img src="/logo.png" alt="kernelMap logo" className="brand-logo" />
        <span className="brand-name">kernelMap</span>
      </button>

      <div className="search-box" ref={boxRef}>
        <div className="search-input-wrap">
          <Search size={13} color="#71717a" />
          <input
            className="search-input"
            placeholder="Search struct, fn, syscall..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onFocus={() => {
              if (results) setOpen(true);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && query.trim()) {
                onSelectSeed(query.trim());
                setOpen(false);
              }
            }}
          />
        </div>

        {open && results && (
          <div className="search-dropdown">
            {syscallsFound.length > 0 && (
              <>
                <div className="search-section-title">System Calls</div>
                {syscallsFound.map((sc) => (
                  <button
                    key={`sc-${sc.id}`}
                    className="search-item"
                    onClick={() => {
                      onOpenSyscall(sc.id);
                      setOpen(false);
                    }}
                  >
                    <div className="search-item-main">
                      <span
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 5,
                          color: "#f59e0b",
                        }}
                      >
                        <Terminal size={11} />
                        {sc.name}()
                      </span>
                    </div>
                    <div className="search-item-sub">
                      {sc.summary || `${sc.def_file}:${sc.def_line}`}
                    </div>
                  </button>
                ))}
              </>
            )}

            {results.structs.length > 0 && (
              <>
                <div className="search-section-title">Structs / Unions</div>
                {results.structs.map((s) => (
                  <button
                    key={`s-${s.id}`}
                    className="search-item"
                    onClick={() => {
                      onSelectSeed(s.name);
                      setQuery(s.name);
                      setOpen(false);
                    }}
                  >
                    <div className="search-item-main">
                      <span>
                        {s.kind} {s.name}
                      </span>
                      <span style={{ color: "#71717a", fontSize: 10.5 }}>
                        {s.size_bytes != null ? `${s.size_bytes}B` : "fwd"}
                      </span>
                    </div>
                    <div className="search-item-sub">
                      {s.defining_file}:{s.defining_line}
                    </div>
                  </button>
                ))}
              </>
            )}

            {results.functions.length > 0 && (
              <>
                <div className="search-section-title">Kernel Functions</div>
                {results.functions.map((f) => (
                  <button
                    key={`f-${f.id}`}
                    className="search-item"
                    onClick={() => {
                      onOpenFunction(f.id);
                      setOpen(false);
                    }}
                  >
                    <div className="search-item-main">
                      <span>{f.name}()</span>
                    </div>
                    <div className="search-item-sub">
                      {f.def_file || f.decl_file}
                    </div>
                  </button>
                ))}
              </>
            )}

            {syscallsFound.length === 0 &&
              results.structs.length === 0 &&
              results.functions.length === 0 && (
                <div style={{ padding: "10px", color: "#a1a1aa" }}>
                  No matching structs, syscalls, or functions.
                </div>
              )}
          </div>
        )}
      </div>

      <div className="presets-row">
        {primaryPresets.map((preset) => (
          <button
            key={preset.id}
            className={`preset-btn curated ${
              seed === preset.seed && depth === preset.depth ? "active" : ""
            }`}
            onClick={() => onSelectPreset(preset)}
            title={`${preset.label}: ${preset.description}`}
          >
            <PresetIcon kind={preset.icon} />
            <span>{preset.label}</span>
          </button>
        ))}

        <div className="more-blocks-wrap" ref={moreRef}>
          <button
            type="button"
            className={`preset-btn ${activeSecondary ? "active" : ""}`}
            onClick={() => setMoreOpen((v) => !v)}
            aria-expanded={moreOpen}
            title="Additional kernel subsystem Control Blocks (Block I/O, Cgroups, Slab, Signals, Security)"
          >
            {activeSecondary ? (
              <PresetIcon kind={activeSecondary.icon} />
            ) : null}
            <span>{activeSecondary ? activeSecondary.label : "More"}</span>
            <ChevronDown size={12} />
          </button>

          {moreOpen && (
            <div className="more-blocks-menu" role="menu">
              <div className="search-section-title" style={{ paddingTop: 4 }}>
                Additional Control Blocks
              </div>
              {secondaryPresets.map((preset) => {
                const isActive =
                  seed === preset.seed && depth === preset.depth;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    role="menuitem"
                    className={`more-block-item ${isActive ? "active" : ""}`}
                    onClick={() => {
                      onSelectPreset(preset);
                      setMoreOpen(false);
                    }}
                  >
                    <div className="more-block-head">
                      <span className="more-block-title">
                        <PresetIcon kind={preset.icon} />
                        <span>{preset.label}</span>
                      </span>
                      {isActive && <Check size={12} color="#22c55e" />}
                    </div>
                    <div className="more-block-desc">{preset.description}</div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <div className="control-group" title="Graph expansion depth around active structs">
        <GitFork size={12} color="#a1a1aa" />
        <select
          className="control-select"
          value={depth}
          onChange={(e) => onDepthChange(Number(e.target.value))}
          aria-label="Graph depth"
        >
          <option value={0}>Curated (0 hops)</option>
          <option value={1}>1 hop</option>
          <option value={2}>2 hops</option>
        </select>
      </div>

      {depth > 0 && (
        <>
          <div className="control-group" title="Edge traversal direction">
            <select
              className="control-select"
              value={direction}
              onChange={(e) => onDirectionChange(e.target.value)}
              aria-label="Graph direction"
            >
              <option value="outgoing">Outgoing</option>
              <option value="both">Both</option>
              <option value="incoming">Incoming</option>
            </select>
          </div>

          <button
            className={`toggle-pill ${hidePlumbing ? "active" : ""}`}
            onClick={onTogglePlumbing}
            title="Hide kernel plumbing types (locks, atomics, counters)"
          >
            {hidePlumbing ? <EyeOff size={12} /> : <Eye size={12} />}
            <span>Hide Plumbing</span>
          </button>
        </>
      )}

      <button
        className={`toggle-pill ${showAllLabels ? "active" : ""}`}
        onClick={onToggleLabels}
        title="Show all edge labels vs only focused/hovered edge labels"
      >
        <Tag size={12} />
        <span>{showAllLabels ? "All Labels" : "Focus Labels"}</span>
      </button>

      <button
        className="toggle-pill"
        onClick={onToggleSourceProvider}
        title={`Clickable file paths open in ${providerLabel}. Click to switch between Bootlin Elixir (cross-referenced) and GitHub (${repoCommit ? `commit ${repoCommit}` : "exact commit"}).`}
      >
        <ExternalLink size={12} />
        <span>{sourceProvider === "elixir" ? "Elixir" : "GitHub"}</span>
      </button>

      <div className="stats-pill">
        {mismatchCount > 0 ? (
          <span className="badge-mismatch">
            <ShieldAlert size={12} />
            {mismatchCount} mismatches
          </span>
        ) : (
          <span
            className="badge-verified"
            title={`${verifiedCount} structs verified against compiled DWARF layouts`}
          >
            <CheckCircle2 size={12} />
            {verifiedCount.toLocaleString()} verified
          </span>
        )}
        <button
          type="button"
          className="about-glow-btn"
          onClick={onOpenAbout}
          title="Learn what kernelMap is and how it is built from the Linux kernel source"
          aria-label="How kernelMap works"
        >
          <Sparkles size={12} className="about-glow-icon" />
          <span>How it works</span>
        </button>
        <a
          className="repo-star-btn"
          href={KERNELMAP_REPO_URL}
          target="_blank"
          rel="noopener noreferrer"
          title="View kernelMap on GitHub and give it a star"
          aria-label="Star kernelMap on GitHub"
        >
          <Github size={12} />
          <span>Star</span>
          <Star size={11} className="repo-star-icon" />
        </a>
      </div>
    </header>
  );
}
