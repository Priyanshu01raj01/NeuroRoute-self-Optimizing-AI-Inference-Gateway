/** Tiny, dependency-free Markdown parser for chat answers (rendered as React elements, never raw HTML). */

export type Inline =
  | { t: "text"; v: string }
  | { t: "code"; v: string }
  | { t: "strong"; c: Inline[] }
  | { t: "em"; c: Inline[] }
  | { t: "del"; c: Inline[] }
  | { t: "link"; href: string; c: Inline[] };

export type Block =
  | { t: "code"; lang: string; v: string }
  | { t: "heading"; level: number; c: Inline[] }
  | { t: "p"; c: Inline[] }
  | { t: "quote"; c: Block[] }
  | { t: "list"; ordered: boolean; start: number; items: { depth: number; c: Inline[] }[] }
  | { t: "table"; head: Inline[][]; rows: Inline[][][] }
  | { t: "hr" };

const FENCE = /^\s*(```|~~~)\s*([\w+#.-]*)\s*$/;
const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const HR = /^\s*([-*_])(\s*\1){2,}\s*$/;
const LIST = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

function splitRow(line: string): string[] {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|")) s = s.slice(0, -1);
  return s.split("|").map((c) => c.trim());
}

export function parseInline(src: string): Inline[] {
  const out: Inline[] = [];
  let i = 0;
  let text = "";
  const flush = () => { if (text) { out.push({ t: "text", v: text }); text = ""; } };
  while (i < src.length) {
    const rest = src.slice(i);
    let m: RegExpMatchArray | null;
    if ((m = rest.match(/^(`+)([\s\S]*?[^`])\1(?!`)/))) {
      flush(); out.push({ t: "code", v: m[2].trim() }); i += m[0].length; continue;
    }
    if ((m = rest.match(/^\[([^\]]+)\]\(\s*(https?:\/\/[^\s)]+|mailto:[^\s)]+)\s*\)/))) {
      flush(); out.push({ t: "link", href: m[2], c: parseInline(m[1]) }); i += m[0].length; continue;
    }
    if ((m = rest.match(/^(\*\*|__)(?=\S)([\s\S]*?\S)\1/))) {
      flush(); out.push({ t: "strong", c: parseInline(m[2]) }); i += m[0].length; continue;
    }
    if ((m = rest.match(/^~~(?=\S)([\s\S]*?\S)~~/))) {
      flush(); out.push({ t: "del", c: parseInline(m[1]) }); i += m[0].length; continue;
    }
    const prev = i > 0 ? src[i - 1] : " ";
    if ((m = rest.match(/^(\*|_)(?=\S)([\s\S]*?\S)\1(?![\w*])/)) && !/\w/.test(prev)) {
      flush(); out.push({ t: "em", c: parseInline(m[2]) }); i += m[0].length; continue;
    }
    if ((m = rest.match(/^https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"]/)) && !/\w/.test(prev)) {
      flush(); out.push({ t: "link", href: m[0], c: [{ t: "text", v: m[0] }] }); i += m[0].length; continue;
    }
    text += src[i];
    i += 1;
  }
  flush();
  return out;
}

export function parseMarkdown(src: string): Block[] {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i += 1; continue; }

    const fence = line.match(FENCE);
    if (fence) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) { body.push(lines[i]); i += 1; }
      i += 1; // closing fence (or end of input while streaming)
      blocks.push({ t: "code", lang: fence[2], v: body.join("\n") });
      continue;
    }
    const h = line.match(HEADING);
    if (h) { blocks.push({ t: "heading", level: h[1].length, c: parseInline(h[2]) }); i += 1; continue; }
    if (HR.test(line)) { blocks.push({ t: "hr" }); i += 1; continue; }

    if (line.trimStart().startsWith(">")) {
      const body: string[] = [];
      while (i < lines.length && lines[i].trimStart().startsWith(">")) { body.push(lines[i].trimStart().replace(/^>\s?/, "")); i += 1; }
      blocks.push({ t: "quote", c: parseMarkdown(body.join("\n")) });
      continue;
    }

    if (line.includes("|") && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1])) {
      const head = splitRow(line).map(parseInline);
      i += 2;
      const rows: Inline[][][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) { rows.push(splitRow(lines[i]).map(parseInline)); i += 1; }
      blocks.push({ t: "table", head, rows });
      continue;
    }

    const li = line.match(LIST);
    if (li) {
      const ordered = /\d/.test(li[2]);
      const items: { depth: number; c: Inline[] }[] = [];
      const base = li[1].length;
      while (i < lines.length) {
        const m = lines[i].match(LIST);
        if (m && /\d/.test(m[2]) === ordered || (m && m[1].length > base)) {
          items.push({ depth: Math.min(3, Math.floor(Math.max(0, m![1].length - base) / 2)), c: parseInline(m![3]) });
          i += 1;
        } else if (!m && lines[i].trim() && /^\s{2,}/.test(lines[i]) && items.length) {
          const last = items[items.length - 1]; // wrapped continuation line
          last.c = [...last.c, { t: "text", v: " " }, ...parseInline(lines[i].trim())];
          i += 1;
        } else break;
      }
      blocks.push({ t: "list", ordered, start: ordered ? parseInt(li[2], 10) || 1 : 1, items });
      continue;
    }

    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !FENCE.test(lines[i]) && !HEADING.test(lines[i]) && !LIST.test(lines[i])
      && !lines[i].trimStart().startsWith(">") && !HR.test(lines[i])) {
      para.push(lines[i].trim());
      i += 1;
    }
    if (!para.length) { para.push(line.trim()); i += 1; }
    blocks.push({ t: "p", c: parseInline(para.join("\n")) });
  }
  return blocks;
}
