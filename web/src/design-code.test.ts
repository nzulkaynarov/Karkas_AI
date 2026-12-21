// The design code is enforced, not just written down (DESIGN_CODE.md «Чего не бывает»):
// the theme is generated from tokens.json, and no source uses colours, type sizes, radii,
// shadows or pixel lengths from outside it.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

// @ts-expect-error — plain ESM build script without type declarations
import { BEGIN, END, themeBlock } from "../scripts/tokens-to-theme.mjs";
import glossary from "../../docs/design/glossary.json";
import tokens from "../../docs/design/tokens.json";

const SRC = join(__dirname);

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "test" ? [] : sources(path);
    return /\.(tsx|ts)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

const RULES: [string, RegExp][] = [
  [
    "a Tailwind palette colour (use a token: ink, surface, brand, ok-tint…)",
    /(?<![\w-])(?:bg|text|border|ring|divide|outline|fill|stroke|from|to|via|placeholder|decoration|accent|caret)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black)(?:-\d{2,3})?(?![\w-])/,
  ],
  ["a Tailwind type size (use display, h1, h2, h3, body, body-sm, label, caption, data, data-lg)", /(?<![\w-])text-(?:xs|sm|base|lg|[2-9]?xl)(?![\w-])/],
  ["a shadow other than shadow-overlay", /(?<![\w-])shadow-(?:2xs|xs|sm|md|lg|xl|2xl|inner)(?![\w-])/],
  ["a radius outside radius-sm/md/lg/full", /(?<![\w-])rounded(?:-[tblrse]{1,2})?-(?:xs|xl|2xl|3xl|4xl)(?![\w-])/],
  ["a pixel or rem length in brackets (use the 4px scale or a size token)", /\[[^\]"'`\s]*\d(?:px|rem)[^\]"'`\s]*\]/],
  ["a hex colour (use var(--color-…))", /["'`]#[0-9a-fA-F]{3,8}["'`]/],
  ["text smaller than 12px", /text-\[(?:[0-9]|1[01])px\]/],
  ["all-caps text (DESIGN_CODE.md «Шрифт»: прописными не набираем)", /(?<![\w-])uppercase(?![\w-])/],
];

describe("design code", () => {
  it("index.css carries the theme generated from tokens.json", () => {
    const css = readFileSync(join(SRC, "index.css"), "utf8");
    const a = css.indexOf(BEGIN);
    const b = css.indexOf(END);
    expect(a).toBeGreaterThanOrEqual(0);
    expect(css.slice(a, b + END.length)).toBe(themeBlock(tokens));
  });

  it("switches off Tailwind's own palette, type scale, radii and shadows", () => {
    const block = themeBlock(tokens) as string;
    for (const ns of ["color", "text", "radius", "shadow", "font"]) {
      expect(block).toContain(`--${ns}-*: initial;`);
    }
  });

  const files = sources(SRC);
  it.each(RULES)("no source uses %s", (_what, re) => {
    const hits: string[] = [];
    for (const file of files) {
      readFileSync(file, "utf8")
        .split("\n")
        .forEach((line, i) => {
          if (re.test(line) && !line.trimStart().startsWith("//")) {
            hits.push(`${relative(SRC, file)}:${i + 1}: ${line.trim().slice(0, 120)}`);
          }
        });
    }
    expect(hits).toEqual([]);
  });

  it("every colour class names a token", () => {
    const names = new Set(tokens.color.tokens.map((t: { name: string }) => t.name));
    names.add("transparent").add("current").add("inherit");
    const unknown = new Set<string>();
    const re =
      /(?<![\w-])(?:bg|text|border(?:-[tblrxy])?|ring|divide|outline|fill|stroke|placeholder|decoration|caret)-([a-z][a-z0-9-]*?)(?:\/\d+)?(?=["'`\s]|$)/g;
    const notColour =
      /^(?:left|right|center|justify|start|end|wrap|nowrap|balance|pretty|ellipsis|clip|none|solid|dashed|dotted|double|hidden|collapse|separate|x|y|t|b|l|r|s|e|\d+|inset|offset.*|opacity.*|cover|contain|auto|fixed|local|scroll|origin|no-repeat|repeat.*|bottom|top|clip-.*|blend.*|linear.*|radial.*|conic.*|[tblrxy]-\d+|underline|overline|line-through|from-font|thickness.*|h\d|display|body(?:-sm)?|label|caption|data(?:-lg)?|current)$/;
    for (const file of sources(SRC)) {
      for (const m of readFileSync(file, "utf8").matchAll(re)) {
        const name = m[1];
        if (!names.has(name) && !notColour.test(name)) unknown.add(`${relative(SRC, file)}: ${m[0]}`);
      }
    }
    expect([...unknown]).toEqual([]);
  });

  it("no Russian text on screen uses a word from the glossary's left column (DESIGN_CODE.md «Язык»)", () => {
    const never = new RegExp(glossary.never_shown.join("|"));
    const hits: string[] = [];
    for (const file of files) {
      const text = readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, ""));
      text.split("\n").forEach((line, i) => {
        const code = line.replace(/\/\/.*$/, "");
        const m = /[А-Яа-яЁё]/.test(code) ? never.exec(code) : null;
        if (m) hits.push(`${relative(SRC, file)}:${i + 1}: ${m[0]}`);
      });
    }
    expect(hits).toEqual([]);
  });

  it("screens say «допустить» inside the firm and «Заказчик», never «утвердить» or «Гость» (plan Ш1)", () => {
    const never = new RegExp(glossary.inside_firm.patterns.join("|"));
    const explained = new Set<string>(glossary.inside_firm.explained_in ?? []);
    const hits: string[] = [];
    for (const file of files.filter((f) => !explained.has(relative(SRC, f)))) {
      readFileSync(file, "utf8")
        .split("\n")
        .forEach((line, i) => {
          const m = never.exec(line.replace(/\/\/.*$/, ""));
          if (m) hits.push(`${relative(SRC, file)}:${i + 1}: ${m[0]}`);
        });
    }
    expect(hits).toEqual([]);
  });
});
