import { describe, expect, it } from "vitest";
import { parseInline, parseMarkdown } from "./markdown";

describe("parseMarkdown", () => {
  it("parses fenced code blocks with language", () => {
    const b = parseMarkdown("Here:\n\n```python\ndef f():\n    return 1\n```\nDone");
    expect(b[0]).toMatchObject({ t: "p" });
    expect(b[1]).toEqual({ t: "code", lang: "python", v: "def f():\n    return 1" });
    expect(b[2]).toMatchObject({ t: "p" });
  });
  it("parses headings, lists, tables and quotes", () => {
    const b = parseMarkdown("## Title\n- a\n- b\n  - nested\n\n1. one\n2. two\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n> note");
    expect(b.map((x) => x.t)).toEqual(["heading", "list", "list", "table", "quote"]);
    expect(b[1]).toMatchObject({ ordered: false, items: [{ depth: 0 }, { depth: 0 }, { depth: 1 }] });
    expect(b[2]).toMatchObject({ ordered: true, start: 1 });
    expect(b[3]).toMatchObject({ t: "table", rows: [[[{ t: "text", v: "1" }], [{ t: "text", v: "2" }]]] });
  });
  it("parses inline formatting and only allows http(s) links", () => {
    expect(parseInline("**bold** and `x = 1` and *it*")).toEqual([
      { t: "strong", c: [{ t: "text", v: "bold" }] }, { t: "text", v: " and " }, { t: "code", v: "x = 1" },
      { t: "text", v: " and " }, { t: "em", c: [{ t: "text", v: "it" }] },
    ]);
    expect(parseInline("[ok](https://groq.com)")[0]).toMatchObject({ t: "link", href: "https://groq.com" });
    expect(parseInline("[bad](javascript:alert(1))")[0]).toMatchObject({ t: "text" });
    expect(parseInline("snake_case_name")).toEqual([{ t: "text", v: "snake_case_name" }]);
  });
});
