import type { ReactNode } from "react";

const TOKEN_RE =
  /(\/\*[\s\S]*?\*\/|\/\/[^\n]*|^[ \t]*#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:0x[0-9a-fA-F]+|\d+[uUlL]*)\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/gm;

const KEYWORDS = new Set([
  "if",
  "else",
  "for",
  "while",
  "do",
  "switch",
  "case",
  "default",
  "break",
  "continue",
  "return",
  "goto",
  "sizeof",
  "typeof",
  "__typeof__",
  "struct",
  "union",
  "enum",
  "typedef",
  "static",
  "inline",
  "__always_inline",
  "noinline",
  "extern",
  "const",
  "volatile",
  "restrict",
  "register",
  "__rcu",
  "__user",
  "__kernel",
  "__force",
  "__must_check",
  "__init",
  "likely",
  "unlikely",
  "NULL",
  "true",
  "false",
]);

const TYPES = new Set([
  "void",
  "char",
  "short",
  "int",
  "long",
  "float",
  "double",
  "signed",
  "unsigned",
  "bool",
  "_Bool",
  "size_t",
  "ssize_t",
  "ptrdiff_t",
  "uintptr_t",
  "intptr_t",
  "u8",
  "u16",
  "u32",
  "u64",
  "s8",
  "s16",
  "s32",
  "s64",
  "__u8",
  "__u16",
  "__u32",
  "__u64",
  "uint8_t",
  "uint16_t",
  "uint32_t",
  "uint64_t",
  "atomic_t",
  "atomic64_t",
  "atomic_long_t",
  "spinlock_t",
  "raw_spinlock_t",
  "loff_t",
  "gfp_t",
  "fmode_t",
  "umode_t",
  "pgprot_t",
  "pgoff_t",
]);

export function highlightC(code: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let key = 0;

  TOKEN_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = TOKEN_RE.exec(code)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(code.slice(lastIndex, match.index));
    }
    const tok = match[0];
    let cls = "";

    if (tok.startsWith("/*") || tok.startsWith("//")) {
      cls = "tok-comment";
    } else if (tok.trimStart().startsWith("#")) {
      cls = "tok-preproc";
    } else if (tok.startsWith('"') || tok.startsWith("'")) {
      cls = "tok-string";
    } else if (/^(0x[0-9a-fA-F]+|\d)/.test(tok)) {
      cls = "tok-number";
    } else if (KEYWORDS.has(tok)) {
      cls = "tok-keyword";
    } else if (TYPES.has(tok) || tok.endsWith("_t")) {
      cls = "tok-type";
    }

    if (cls) {
      nodes.push(
        <span key={key++} className={cls}>
          {tok}
        </span>
      );
    } else {
      nodes.push(tok);
    }
    lastIndex = match.index + tok.length;
  }

  if (lastIndex < code.length) {
    nodes.push(code.slice(lastIndex));
  }
  return nodes;
}

function classifyToken(tok: string): string {
  if (tok.startsWith("/*") || tok.startsWith("//")) return "tok-comment";
  if (tok.trimStart().startsWith("#")) return "tok-preproc";
  if (tok.startsWith('"') || tok.startsWith("'")) return "tok-string";
  if (/^(0x[0-9a-fA-F]+|\d)/.test(tok)) return "tok-number";
  if (KEYWORDS.has(tok)) return "tok-keyword";
  if (TYPES.has(tok) || tok.endsWith("_t")) return "tok-type";
  return "";
}

export function highlightCLines(code: string): ReactNode[][] {
  const normalized = code.replace(/\r\n/g, "\n");
  const lines: ReactNode[][] = [[]];
  let key = 0;

  const pushChunk = (text: string, cls: string) => {
    if (!text) return;
    const parts = text.split("\n");
    for (let i = 0; i < parts.length; i += 1) {
      if (i > 0) {
        lines.push([]);
      }
      const seg = parts[i];
      if (!seg) continue;
      const curLine = lines[lines.length - 1];
      if (cls) {
        curLine.push(
          <span key={key++} className={cls}>
            {seg}
          </span>
        );
      } else {
        curLine.push(seg);
      }
    }
  };

  let lastIndex = 0;
  TOKEN_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = TOKEN_RE.exec(normalized)) !== null) {
    if (match.index > lastIndex) {
      pushChunk(normalized.slice(lastIndex, match.index), "");
    }
    const tok = match[0];
    pushChunk(tok, classifyToken(tok));
    lastIndex = match.index + tok.length;
  }

  if (lastIndex < normalized.length) {
    pushChunk(normalized.slice(lastIndex), "");
  }

  return lines;
}
