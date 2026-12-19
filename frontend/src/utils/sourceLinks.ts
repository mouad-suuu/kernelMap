export type SourceLinkProvider = "elixir" | "github";

export interface SourceRepoMeta {
  repoName?: string | null;
  repoCommit?: string | null;
}

export const KERNELMAP_REPO_URL = "https://github.com/mouad-suuu/kernelMap";
export const DEFAULT_SOURCE_PROVIDER: SourceLinkProvider = "elixir";
const STORAGE_KEY = "documenter:sourceProvider";

export function loadSourceProvider(): SourceLinkProvider {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === "elixir" || raw === "github") {
      return raw;
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
  return DEFAULT_SOURCE_PROVIDER;
}

export function saveSourceProvider(provider: SourceLinkProvider): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, provider);
  } catch {
    // Ignore storage errors
  }
}

export function buildSourceUrl(
  filePath: string | null | undefined,
  line?: number | null,
  provider: SourceLinkProvider = DEFAULT_SOURCE_PROVIDER,
  repoMeta?: SourceRepoMeta
): string | null {
  if (!filePath) return null;
  const trimmed = filePath.trim();
  if (!trimmed || trimmed.startsWith("/") || trimmed.includes("..")) {
    return null;
  }
  if (repoMeta?.repoName && repoMeta.repoName !== "linux") {
    return null;
  }

  const cleanPath = trimmed
    .replace(/^\.\//, "")
    .split("/")
    .map((seg) => encodeURIComponent(seg))
    .join("/");
  const lineSuffix = line && line > 0 ? `#L${line}` : "";

  if (provider === "github") {
    const ref = repoMeta?.repoCommit?.trim() || "master";
    return `https://github.com/torvalds/linux/blob/${encodeURIComponent(ref)}/${cleanPath}${lineSuffix}`;
  }

  return `https://elixir.bootlin.com/linux/latest/source/${cleanPath}${lineSuffix}`;
}

export function buildRepoTreeUrl(repoMeta?: SourceRepoMeta): string | null {
  if (repoMeta?.repoName && repoMeta.repoName !== "linux") {
    return null;
  }
  const ref = repoMeta?.repoCommit?.trim();
  if (!ref) return null;
  return `https://github.com/torvalds/linux/tree/${encodeURIComponent(ref)}`;
}

export function getProviderLabel(
  provider: SourceLinkProvider,
  repoCommit?: string | null
): string {
  if (provider === "github") {
    return `GitHub @${repoCommit?.trim() || "master"}`;
  }
  return "Bootlin Elixir";
}
