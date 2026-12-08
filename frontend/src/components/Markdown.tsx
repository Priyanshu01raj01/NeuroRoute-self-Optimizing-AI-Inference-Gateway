import type { ReactNode } from "react";
import { parseMarkdown, type Block, type Inline } from "../lib/markdown";

/** Renders a chat answer's Markdown (headings, lists, tables, quotes, code blocks) without raw HTML. */
export function Markdown({ text }: { text: string }) {
  return <div className="space-y-2 break-words">{parseMarkdown(text).map((b, i) => renderBlock(b, i))}</div>;
}

function renderInline(nodes: Inline[]): ReactNode[] {
  return nodes.map((n, i) => {
    switch (n.t) {
      case "text": return <span key={i} className="whitespace-pre-wrap">{n.v}</span>;
      case "code": return <code key={i} className="rounded bg-white/10 px-1 py-0.5">{n.v}</code>;
      case "strong": return <strong key={i} className="font-semibold">{renderInline(n.c)}</strong>;
      case "em": return <em key={i}>{renderInline(n.c)}</em>;
      case "del": return <del key={i}>{renderInline(n.c)}</del>;
      case "link": return <a key={i} href={n.href} target="_blank" rel="noopener noreferrer" className="text-accent underline">{renderInline(n.c)}</a>;
    }
  });
}

const HEADING_SIZE = ["", "text-base", "text-sm", "text-sm", "text-xs", "text-xs", "text-xs"];

function renderBlock(b: Block, key: number): ReactNode {
  switch (b.t) {
    case "code":
      return (
        <div key={key} className="overflow-hidden rounded-lg border border-white/10 bg-black/40">
          {b.lang && <div className="border-b border-white/10 px-3 py-1 text-[11px] text-ink-2">{b.lang}</div>}
          <pre className="overflow-auto p-3"><code>{b.v}</code></pre>
        </div>
      );
    case "heading":
      return <div key={key} role="heading" aria-level={b.level} className={`font-semibold text-ink ${HEADING_SIZE[b.level]}`}>{renderInline(b.c)}</div>;
    case "p":
      return <p key={key}>{renderInline(b.c)}</p>;
    case "quote":
      return <blockquote key={key} className="border-l-2 border-white/20 pl-3 text-ink-2">{b.c.map(renderBlock)}</blockquote>;
    case "hr":
      return <hr key={key} className="border-white/10" />;
    case "list": {
      const Tag = b.ordered ? "ol" : "ul";
      return (
        <Tag key={key} start={b.ordered ? b.start : undefined} className={`space-y-1 pl-5 ${b.ordered ? "list-decimal" : "list-disc"}`}>
          {b.items.map((it, i) => <li key={i} style={{ marginLeft: `${it.depth * 1.25}rem` }}>{renderInline(it.c)}</li>)}
        </Tag>
      );
    }
    case "table":
      return (
        <div key={key} className="overflow-auto">
          <table className="w-full border-collapse text-left">
            <thead><tr>{b.head.map((c, i) => <th key={i} className="border border-white/10 px-2 py-1 font-semibold">{renderInline(c)}</th>)}</tr></thead>
            <tbody>{b.rows.map((r, ri) => <tr key={ri}>{r.map((c, ci) => <td key={ci} className="border border-white/10 px-2 py-1">{renderInline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      );
  }
}
