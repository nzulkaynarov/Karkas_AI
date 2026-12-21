// Mockup kit of the Karkas design code: every screen is composed from these parts only.
// Values come from ../tokens.json; icons are the real Lucide paths from web/node_modules.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "../../..");
export const TOKENS = JSON.parse(fs.readFileSync(path.join(HERE, "../tokens.json"), "utf8"));

const camel = (s) => s.replace(/-(\w)/g, (_, c) => c.toUpperCase());
export const C = Object.fromEntries(TOKENS.color.tokens.map((t) => [camel(t.name), t.value]));
const R = Object.fromEntries(TOKENS.radius.tokens.map((t) => [t.name.replace("radius-", ""), t.value]));
const SANS = TOKENS.type.families.sans.replace(/"/g, "'");
const MONO = TOKENS.type.families.mono.replace(/"/g, "'");
const SHADOW = TOKENS.shadow.tokens[0].value;
export const TS = {};
for (const g of TOKENS.type.groups)
  for (const s of g.styles)
    TS[camel(s.name)] =
      `font-size: ${s.fontSize}; line-height: ${s.lineHeight}; font-weight: ${s.fontWeight}` +
      (s.letterSpacing ? `; letter-spacing: ${s.letterSpacing}` : "") +
      (g.family === "mono" ? `; font-family: ${MONO}` : "");

// ---------- icons ----------
const ICON_DIR = path.join(REPO, "web/node_modules/lucide-react/dist/esm/icons");
const iconCache = {};
export function ico(name, size = 20, extra = "") {
  if (!iconCache[name]) {
    const src = fs.readFileSync(path.join(ICON_DIR, `${name}.js`), "utf8");
    const nodes = new Function(`return ${/createLucideIcon\("[^"]+", (\[[\s\S]*?\])\);/.exec(src)[1]}`)();
    iconCache[name] = nodes
      .map(([tag, a]) => `<${tag} ${Object.entries(a).filter(([k]) => k !== "key").map(([k, v]) => `${k}="${v}"`).join(" ")}></${tag}>`)
      .join("");
  }
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="flex: none; ${extra}">${iconCache[name]}</svg>`;
}

// ---------- layout primitives ----------
export const row = (gap, items, extra = "") =>
  `<div style="display: flex; flex-direction: row; gap: ${gap}px; align-items: center; ${extra}">${[].concat(items).join("")}</div>`;
export const col = (gap, items, extra = "") =>
  `<div style="display: flex; flex-direction: column; gap: ${gap}px; ${extra}">${[].concat(items).join("")}</div>`;
export const grid = (n, gap, items, extra = "") =>
  `<div style="display: grid; grid-template-columns: repeat(${n}, minmax(0, 1fr)); gap: ${gap}px; ${extra}">${[].concat(items).join("")}</div>`;
export const split = (main, side, sideW = 360) =>
  `<div style="display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start"><div style="flex: 999 1 520px; min-width: 0; display: flex; flex-direction: column; gap: 24px">${[].concat(main).join("")}</div><div style="flex: 1 1 ${sideW}px; min-width: 0; display: flex; flex-direction: column; gap: 24px">${[].concat(side).join("")}</div></div>`;
export const tx = (style, text, color = C.ink, extra = "", tag = "div") =>
  `<${tag} style="margin: 0; ${TS[style]}; color: ${color}; ${extra}">${text}</${tag}>`;
export const spacer = () => `<div style="flex: 1 1 0"></div>`;
export const mono = (text, color = C.ink) => `<span style="${TS.data}; color: ${color}; white-space: nowrap">${text}</span>`;

// ---------- atoms ----------
const BTN = {
  primary: `background: ${C.brand}; color: ${C.onBrand}; border: 1px solid ${C.brand}`,
  secondary: `background: ${C.surface}; color: ${C.ink}; border: 1px solid ${C.lineStrong}`,
  quiet: `background: transparent; color: ${C.brand}; border: 1px solid transparent`,
  danger: `background: ${C.danger}; color: ${C.onBrand}; border: 1px solid ${C.danger}`,
  off: `background: ${C.sunken}; color: ${C.ink2}; border: 1px solid ${C.line}; cursor: not-allowed`,
};
export function btn(label, kind = "secondary", o = {}) {
  const h = o.sm ? 36 : 44;
  const style = `display: inline-flex; align-items: center; justify-content: center; gap: 8px; height: ${h}px; padding: 0 ${o.sm ? 12 : 16}px; border-radius: ${R.md}; ${BTN[kind]}; ${TS.label}; font-family: inherit; text-decoration: none; white-space: nowrap; box-sizing: border-box; cursor: pointer; ${o.block ? "width: 100%;" : ""} ${o.extra ?? ""}`;
  const inner = `${o.icon ? ico(o.icon, 18) : ""}${label}`;
  if (kind === "off") return `<button type="button" disabled style="${style}">${inner}</button>`;
  return o.href ? `<a href="${o.href}" style="${style}">${inner}</a>` : `<button type="button" style="${style}">${inner}</button>`;
}
export const iconBtn = (icon, label) =>
  `<button type="button" aria-label="${label}" style="display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: ${R.md}; background: transparent; border: 1px solid transparent; color: ${C.ink2}; cursor: pointer">${ico(icon, 20)}</button>`;

const TONE = {
  neutral: [C.sunken, C.ink2, null],
  info: [C.brandTint, C.brand, null],
  attention: [C.attentionTint, C.attentionInk, "clock"],
  ok: [C.okTint, C.okInk, "check"],
  danger: [C.dangerTint, C.dangerInk, "triangle-alert"],
};
export function badge(text, tone = "neutral", icon) {
  const [bg, fg, ic] = TONE[tone];
  const i = icon === false ? null : (icon ?? ic);
  return `<span style="display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: ${R.sm}; background: ${bg}; color: ${fg}; ${TS.caption}; white-space: nowrap">${i ? ico(i, 12) : ""}${text}</span>`;
}
// The one solid signal of the product: the move is yours.
export const turn = (text = "Ждёт вас") =>
  `<span style="display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px; border-radius: ${R.full}; background: ${C.attention}; color: ${C.ink}; ${TS.caption}; font-weight: 600; white-space: nowrap">${text}</span>`;

export function card(body, o = {}) {
  const head = o.title
    ? row(12, [tx("h2", o.title, C.ink, "", "h2"), o.meta ?? "", spacer(), o.action ?? ""], "flex-wrap: wrap")
    : "";
  return `<section style="background: ${o.bg ?? C.surface}; border: 1px solid ${o.border ?? C.line}; border-radius: ${R.lg}; padding: ${o.pad ?? 24}px; display: flex; flex-direction: column; gap: ${o.gap ?? 16}px; min-width: 0; box-sizing: border-box; ${o.extra ?? ""}">${head}${[].concat(body).join("")}</section>`;
}
export const kv = (pairs, cols = 1) =>
  `<dl style="margin: 0; display: grid; grid-template-columns: repeat(${cols}, minmax(0, 1fr)); gap: 12px 24px">${pairs
    .map(([k, v]) => `<div style="min-width: 0"><dt style="${TS.caption}; color: ${C.ink3}">${k}</dt><dd style="margin: 2px 0 0; ${TS.body}; color: ${C.ink}">${v}</dd></div>`)
    .join("")}</dl>`;
export const figure = (label, value, sub = "", tone = C.ink) =>
  `<div style="display: flex; flex-direction: column; gap: 4px; min-width: 0">${tx("caption", label, C.ink3)}<div style="${TS.dataLg}; color: ${tone}; white-space: nowrap">${value}</div>${sub ? tx("bodySm", sub, C.ink2) : ""}</div>`;

// Plain <table>: one header row, widths in % on its cells, lines drawn on cells.
export function tbl(cols, rows, o = {}) {
  const cell = (c, i, tag, last) =>
    `<${tag}${tag === "th" ? ' scope="col"' : ""} style="${tag === "th" ? `width: ${cols[i].w}%; background: ${C.sunken}; ${TS.caption}; color: ${C.ink2};` : `${TS.bodySm}; color: ${C.ink};`} text-align: ${cols[i].right ? "right" : "left"}; padding: ${o.dense ? 8 : 12}px 16px; vertical-align: middle; ${last ? "" : `border-bottom: 1px solid ${C.line};`}">${c === "" ? "<br>" : c}</${tag}>`;
  const foot = o.foot
    ? `<tfoot><tr>${o.foot.map((c, i) => `<td style="${TS.label}; color: ${C.ink}; text-align: ${cols[i].right ? "right" : "left"}; padding: 12px 16px; border-top: 1px solid ${C.line}; background: ${C.ground}">${c === "" ? "<br>" : c}</td>`).join("")}</tr></tfoot>`
    : "";
  return `<div style="overflow-x: auto; border: 1px solid ${C.line}; border-radius: ${R.lg}; background: ${C.surface}"><table class="t" style="width: 100%; min-width: ${o.minW ?? 640}px"><thead><tr>${cols.map((c, i) => cell(c.h, i, "th")).join("")}</tr></thead><tbody>${rows
    .map((r, ri) => `<tr>${r.map((c, i) => cell(c, i, "td", ri === rows.length - 1)).join("")}</tr>`)
    .join("")}</tbody>${foot}</table></div>`;
}

export function notice(tone, title, text = "", action = "") {
  const [bg, fg, ic] = TONE[tone];
  return `<div style="display: flex; gap: 12px; align-items: flex-start; padding: 12px 16px; border-radius: ${R.md}; background: ${bg}; color: ${fg}; flex-wrap: wrap">${ico(ic ?? "info", 20, "margin-top: 2px")}<div style="flex: 1 1 240px; min-width: 0">${tx("label", title, fg)}${text ? tx("bodySm", text, C.ink, "margin-top: 2px") : ""}</div>${action}</div>`;
}

let fid = 0;
export function field(label, value = "", o = {}) {
  const id = `f${++fid}`;
  const base = `width: 100%; box-sizing: border-box; border: 1px solid ${o.error ? C.danger : C.lineStrong}; border-radius: ${R.md}; background: ${C.surface}; color: ${C.ink}; ${TS.body}; font-family: inherit; padding: 0 12px`;
  let ctl;
  if (o.kind === "select")
    ctl = `<select id="${id}" style="${base}; height: 44px">${[].concat(value).map((v) => `<option>${v}</option>`).join("")}</select>`;
  else if (o.kind === "area")
    ctl = `<textarea id="${id}" rows="${o.rows ?? 3}" placeholder="${o.ph ?? ""}" style="${base}; padding: 10px 12px; resize: vertical">${value}</textarea>`;
  else ctl = `<input id="${id}" type="text" value="${value}" placeholder="${o.ph ?? ""}" style="${base}; height: 44px${o.mono ? `; font-family: ${MONO}` : ""}">`;
  const note = o.error ? tx("bodySm", o.error, C.dangerInk) : o.hint ? tx("bodySm", o.hint, C.ink2) : "";
  return `<div style="display: flex; flex-direction: column; gap: 6px; min-width: 0; ${o.extra ?? ""}"><label for="${id}" style="${TS.label}; color: ${C.ink}">${label}</label>${ctl}${note}</div>`;
}
export function check(label, on = false, hint = "") {
  const id = `f${++fid}`;
  return `<div style="display: flex; gap: 12px; align-items: flex-start"><input id="${id}" type="checkbox" ${on ? "checked" : ""} style="width: 20px; height: 20px; margin: 2px 0 0; accent-color: ${C.brand}; flex: none"><label for="${id}" style="${TS.body}; color: ${C.ink}">${label}${hint ? `<span style="display: block; ${TS.bodySm}; color: ${C.ink2}">${hint}</span>` : ""}</label></div>`;
}
export const tabs = (items, active = 0) =>
  `<div role="tablist" style="display: flex; gap: 4px; border-bottom: 1px solid ${C.line}; flex-wrap: wrap">${items
    .map((t, i) => `<button type="button" role="tab" aria-selected="${i === active}" style="height: 44px; padding: 0 16px; background: transparent; border: 0; border-bottom: 2px solid ${i === active ? C.brand : "transparent"}; margin-bottom: -1px; color: ${i === active ? C.brand : C.ink2}; ${TS.label}; font-family: inherit; cursor: pointer; white-space: nowrap">${t}</button>`)
    .join("")}</div>`;

// The eight stages of the reference process (docs/PROCESS.md), numbered 0-7 as there.
export const STAGES = ["Обращение", "Задание", "Концепция", "Проект", "Документация и договор", "Стройка", "Сдача", "Гарантия"];
// The one path of any piece of work, whoever does it: a specialist, an invited company or the AI.
export const STEPS = ["Задание", "Исходные", "Работа", "Результат", "Расчёт", "Проверка", "Пакет", "Подпись"];
// Work that changes nothing in the object (a reference, an AI draft) ends at the internal check.
export const STEPS_IN = STEPS.slice(0, 6);
export function stagebar(current, names = STAGES) {
  const base = names === STAGES ? 0 : 1;
  return `<ol style="list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(${names.length}, minmax(0, 1fr)); gap: 4px">${names.map((s, i) => {
    const done = i < current, now = i === current;
    const dot = done
      ? `<span style="display: inline-flex; width: 24px; height: 24px; border-radius: ${R.full}; background: ${C.ok}; color: ${C.onBrand}; align-items: center; justify-content: center">${ico("check", 14)}</span>`
      : `<span style="display: inline-flex; width: 24px; height: 24px; border-radius: ${R.full}; background: ${now ? C.brand : C.surface}; border: 1px solid ${now ? C.brand : C.lineStrong}; color: ${now ? C.onBrand : C.ink2}; align-items: center; justify-content: center; ${TS.caption}; box-sizing: border-box">${i + base}</span>`;
    return `<li style="display: flex; flex-direction: column; gap: 8px; padding-top: 8px; border-top: 3px solid ${done ? C.ok : now ? C.brand : C.line}; min-width: 0">${dot}<span style="${TS.label}; color: ${now ? C.brand : done ? C.ink : C.ink2}; overflow-wrap: anywhere">${s}</span></li>`;
  }).join("")}</ol>`;
}
const initials = (n) => n.split(" ").map((p) => p[0]).slice(0, 2).join("");
export const AI = "ИИ-ГИП";
export const avatar = (name, size = 36) =>
  name === AI
    ? `<span aria-hidden="true" style="display: inline-flex; width: ${size}px; height: ${size}px; border-radius: ${R.full}; background: ${C.brandDeep}; color: ${C.onBrand}; align-items: center; justify-content: center; flex: none">${ico("sparkles", Math.round(size * 0.5))}</span>`
    : `<span aria-hidden="true" style="display: inline-flex; width: ${size}px; height: ${size}px; border-radius: ${R.full}; background: ${C.brandTint}; color: ${C.brand}; align-items: center; justify-content: center; ${TS.caption}; font-weight: 600; flex: none">${initials(name)}</span>`;
export const person = (name, role = "") =>
  row(12, [avatar(name), `<div style="min-width: 0">${tx("label", name)}${role ? tx("bodySm", role, C.ink2) : ""}</div>`]);
export const who = (name) => `<span style="display: inline-flex; align-items: center; gap: 8px; white-space: nowrap; ${TS.bodySm}; color: ${C.ink}">${avatar(name, 24)}${name}</span>`;
export const plainPage = (title, sub, body, maxW = 1296) =>
  `<div style="min-height: 100vh; background: ${C.ground}; color: ${C.ink}; font-family: ${SANS}; padding: 32px; box-sizing: border-box"><div style="max-width: ${maxW}px; margin: 0 auto; display: flex; flex-direction: column; gap: 24px"><div style="display: flex; align-items: center; gap: 12px">${MARK_SVG(40)}<div>${tx("h1", title, C.ink, "", "h1")}${tx("body", sub, C.ink2)}</div></div>${[].concat(body).join("")}</div></div>`;
export const msg = (name, role, time, text, extra = "") =>
  `<div style="display: flex; gap: 12px; align-items: flex-start">${avatar(name)}<div style="flex: 1 1 0; min-width: 0">${row(8, [tx("label", name), tx("bodySm", role, C.ink2), spacer(), tx("caption", time, C.ink3)], "flex-wrap: wrap")}${tx("body", text, C.ink, "margin-top: 4px")}${extra}</div></div>`;
export const diff = (what, was, now, stack = false) =>
  `<div style="display: flex; flex-direction: ${stack ? "column" : "row"}; flex-wrap: ${stack ? "nowrap" : "wrap"}; gap: ${stack ? 4 : 12}px; align-items: stretch"><div style="flex: ${stack ? "0 0 auto" : "1 1 160px"}; padding: 12px 16px; border-radius: ${R.md}; background: ${C.sunken}">${tx("caption", `Было · ${what}`, C.ink2)}<div style="${TS.dataLg}; color: ${C.ink2}; text-decoration: line-through">${was}</div></div><div style="display: flex; align-items: center; justify-content: center; color: ${C.ink2}">${ico(stack ? "arrow-down" : "arrow-right", 20)}</div><div style="flex: ${stack ? "0 0 auto" : "1 1 160px"}; padding: 12px 16px; border-radius: ${R.md}; background: ${C.brandTint}">${tx("caption", `Станет · ${what}`, C.brand)}<div style="${TS.dataLg}; color: ${C.ink}">${now}</div></div></div>`;
export const fileRow = (name, meta, right = "") =>
  `<div style="display: flex; gap: 12px; align-items: center; padding: 12px 0; border-bottom: 1px solid ${C.line}; flex-wrap: wrap"><span style="color: ${C.ink2}; display: inline-flex">${ico("file-text", 20)}</span><div style="flex: 1 1 140px; min-width: 0">${tx("label", name)}${tx("bodySm", meta, C.ink2)}</div>${right}</div>`;
export const listRow = (left, right = "", o = {}) =>
  `<div style="display: flex; gap: 12px; align-items: center; padding: 12px 0; ${o.last ? "" : `border-bottom: 1px solid ${C.line};`} flex-wrap: wrap"><div style="flex: 1 1 220px; min-width: 0">${left}</div>${right}</div>`;
export const slot = (label, ratio = "4 / 3", extra = "") =>
  `<div data-picture-slot style="width: 100%; aspect-ratio: ${ratio}; background: ${C.sunken}; border-radius: ${R.md}; display: flex; align-items: center; justify-content: center; color: ${C.ink2}; ${TS.caption}; ${extra}">${label}</div>`;
export const progress = (pct, label = "") =>
  `<div style="display: flex; flex-direction: column; gap: 6px">${label ? row(8, [tx("label", label), spacer(), mono(`${pct}%`)]) : ""}<div role="img" aria-label="Выполнено ${pct}%" style="height: 8px; border-radius: ${R.full}; background: ${C.sunken}; overflow: hidden"><div style="width: ${pct}%; height: 8px; background: ${C.brand}"></div></div></div>`;

// Where a value or a document comes from. Fixed vocabulary, drawn with the status badge.
const ORIGIN = {
  code: ["neutral", "calculator", "Расчёт"],
  ai: ["info", "sparkles", "Предложение ИИ-ГИП"],
  human: ["ok", "user-check", "Утверждено"],
  proxy: ["neutral", "user-pen", "Внесено за участника"],
  admit: ["info", "user-check", "Допущено"],
  signed: ["ok", "pen-line", "Подписано"],
};
export const origin = (kind, text) => badge(text ?? ORIGIN[kind][2], ORIGIN[kind][0], ORIGIN[kind][1]);
// The rule of the product in one row: code decides, the AI proposes, a person approves.
// Each argument is [state, text]; state: ok | wait | off | bad.
export function trio(code, ai, human) {
  const cell = ([state, text], icon, label) => {
    const [bg, fg] = { ok: [C.okTint, C.okInk], wait: [C.attentionTint, C.attentionInk], off: [C.sunken, C.ink2], bad: [C.dangerTint, C.dangerInk] }[state];
    return `<div style="flex: 1 1 96px; min-width: 0; display: flex; flex-direction: column; gap: 4px; padding: 10px 12px; border-radius: ${R.md}; background: ${bg}"><span style="display: inline-flex; align-items: center; gap: 6px; ${TS.caption}; color: ${fg}">${ico(icon, 14)}${label}</span><span style="${TS.bodySm}; color: ${C.ink}">${text}</span></div>`;
  };
  return `<div role="group" aria-label="Расчёт, предложение ИИ-ГИП, утверждение человеком" style="display: flex; gap: 4px; flex-wrap: wrap">${cell(code, "calculator", "Расчёт")}${cell(ai, "sparkles", AI)}${cell(human, "user-check", "Человек")}</div>`;
}

// ---------- drawings (stand in for the stock 3D viewer and the plan) ----------
export function house(o = {}) {
  const s = 14, ox = 296, oy = 92;
  const p = (x, y, z) => `${(ox + (x - y) * 0.866 * s).toFixed(1)},${(oy + (x + y) * 0.5 * s - z * s).toFixed(1)}`;
  const poly = (pts, fill, stroke = C.ink2, sw = 1) => `<polygon points="${pts.map((q) => p(...q)).join(" ")}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" stroke-linejoin="round"></polygon>`;
  const box = (x, y, w, d, h, ridge) => {
    const out = [
      poly([[x, y + d, 0], [x + w, y + d, 0], [x + w, y + d, h], [x, y + d, h]], "#ffffff"),
      poly([[x + w, y, 0], [x + w, y + d, 0], [x + w, y + d, h], [x + w, y, h]], C.sunken),
    ];
    if (ridge) {
      out.push(poly([[x + w, y, h], [x + w, y + d, h], [x + w, y + d / 2, h + ridge]], C.sunken));
      out.push(poly([[x, y + d, h], [x + w, y + d, h], [x + w, y + d / 2, h + ridge], [x, y + d / 2, h + ridge]], C.brandDeep, C.brandDeep));
    } else out.push(poly([[x, y, h], [x + w, y, h], [x + w, y + d, h], [x, y + d, h]], C.line));
    return out.join("");
  };
  const win = (x, w, hot) => poly([[x, 14, 0.9], [x + w, 14, 0.9], [x + w, 14, 2.3], [x, 14, 2.3]], hot ? C.attention : C.brandTint, hot ? C.ink : C.brand, hot ? 2 : 1);
  const tree = (x, y) => `<circle cx="${p(x, y, 1.2).split(",")[0]}" cy="${p(x, y, 1.2).split(",")[1]}" r="11" fill="${C.okTint}" stroke="${C.ok}"></circle>`;
  return `<div style="background: ${C.ground}; border: 1px solid ${C.line}; border-radius: ${R.lg}; overflow: hidden; ${o.extra ?? ""}"><svg role="img" aria-label="3D-модель дома на участке" viewBox="0 0 600 ${o.vh ?? 410}" style="display: block; width: 100%; height: auto">${poly([[-4, -3, 0], [24, -3, 0], [24, 20, 0], [-4, 20, 0]], "#ffffff", C.line)}${tree(-1, 2)}${tree(1.5, 0)}${box(17.5, -1, 5, 4.5, 2.4)}${box(2, 6, 13, 8, 3, 2.2)}${win(3.2, 2)}${win(6.6, 2.4, o.hot)}${win(10.6, 1.2)}${poly([[12.6, 14, 0], [13.8, 14, 0], [13.8, 14, 2.2], [12.6, 14, 2.2]], C.sunken)}${tree(19, 16)}${tree(-2, 17)}</svg></div>`;
}
export function plan(o = {}) {
  const rooms = [[20, 20, 200, 150, "Гостиная", "28,4 м²"], [220, 20, 140, 150, "Кухня", "17,9 м²"], [360, 20, 120, 90, "Спальня", "11,2 м²"], [360, 110, 120, 60, "Санузел", "5,6 м²"], [20, 170, 460, 70, "Веранда", "24,0 м²"]];
  return `<div style="background: ${C.surface}; border: 1px solid ${C.line}; border-radius: ${R.lg}; overflow: hidden"><svg role="img" aria-label="План дома" viewBox="0 0 500 260" style="display: block; width: 100%; height: auto; font-family: ${SANS}">${rooms
    .map(([x, y, w, h, n, a], i) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${o.hot === i ? C.brandTint : "#ffffff"}" stroke="${C.ink}" stroke-width="3"></rect><text x="${x + w / 2}" y="${y + h / 2 - 2}" text-anchor="middle" font-size="13" font-weight="600" fill="${C.ink}">${n}</text><text x="${x + w / 2}" y="${y + h / 2 + 15}" text-anchor="middle" font-size="11" fill="${C.ink2}">${a}</text>`)
    .join("")}<rect x="270" y="14" width="50" height="12" fill="${C.attention}" stroke="${C.ink}" stroke-width="2"></rect><text x="295" y="10" text-anchor="middle" font-size="11" font-weight="600" fill="${C.ink}">О8</text></svg></div>`;
}

// ---------- identity ----------
export const MARK_SVG = (size = 32) =>
  `<svg role="img" aria-label="Каркас" width="${size}" height="${size}" viewBox="0 0 32 32" style="flex: none"><rect width="32" height="32" rx="7" fill="${C.brandDeep}"></rect><rect x="8" y="7" width="4" height="18" fill="${C.onBrand}"></rect><polygon points="12,16 19.5,7 24.5,7 17,16 24.5,25 19.5,25" fill="${C.onBrand}"></polygon><circle cx="14.5" cy="16" r="3" fill="${C.attention}"></circle></svg>`;
const markOnDeep = (size = 28) =>
  `<svg role="img" aria-label="Каркас" width="${size}" height="${size}" viewBox="0 0 32 32" style="flex: none"><rect x="8" y="7" width="4" height="18" fill="${C.onBrand}"></rect><polygon points="12,16 19.5,7 24.5,7 17,16 24.5,25 19.5,25" fill="${C.onBrand}"></polygon><circle cx="14.5" cy="16" r="3" fill="${C.attention}"></circle></svg>`;

// ---------- layout 1: the workspace (internal roles) ----------
const OBJECT_NAV = [
  ["overview", "Обзор", "layout-dashboard", "Overview"],
  ["tasks", "Задания", "list-checks", "Tasks"],
  ["model", "Модель", "box", "Model"],
  ["docs", "Документы", "file-text", "Documents"],
  ["issues", "Замечания", "message-square", "Issues"],
  ["money", "Деньги", "wallet", "Money"],
  ["build", "Стройка", "hard-hat", "Schedule"],
  ["supply", "Закупка", "truck", "Procurement"],
  ["team", "Команда", "users", "Team"],
  ["source", "Исходные", "folder-open", "Passport"],
];
const COMPANY_NAV = [
  ["objects", "Объекты", "building-2", "Objects"],
  ["mywork", "Мои дела", "inbox", "MyWork"],
  ["people", "Люди и доступ", "user-cog", "People"],
];
// Sections opened to a participant: data of the invitation, not of the program.
export const ROLE_NAV = {
  "ГИП": ["overview", "tasks", "model", "docs", "issues", "money", "build", "supply", "team", "source"],
  "Специалист": ["overview", "tasks", "model", "docs", "issues", "team", "source"],
  "Дизайнер": ["overview", "tasks", "model", "docs", "issues", "team", "source"],
  "Прораб": ["overview", "tasks", "build", "model", "docs", "issues", "supply", "team"],
  "Снабжение": ["overview", "tasks", "supply", "docs", "issues", "team"],
  "Надзор": ["overview", "build", "model", "docs", "issues", "team"],
};
export const OBJ = { code: "KRK-004", name: "Дом на Садовой", stage: 3 };
export const ME = { "ГИП": "Рустам Каримов", "Специалист": "Дильшод Юсупов", "Дизайнер": "Камила Ахмедова", "Прораб": "Бахтиёр Назаров", "Снабжение": "Нодира Саидова", "Надзор": "Олег Ли" };
// What the participant is on this object (free text) and the access level (one of five fixed in code).
const ME_LABEL = { "ГИП": "ГИП · ведёт объект", "Специалист": "Электрика · ведёт раздел", "Дизайнер": "Дизайн · ведёт раздел", "Прораб": "Прораб · ведёт раздел", "Снабжение": "Снабжение · ведёт раздел", "Надзор": "Независимый контроль · проверяет" };

function navItem([id, label, icon, file], active, count) {
  const on = id === active;
  return `<a href="${file}.dc.html" ${on ? 'aria-current="page"' : ""} style="display: flex; align-items: center; gap: 12px; height: 40px; padding: 0 12px; border-radius: ${R.md}; background: ${on ? "rgba(255, 255, 255, 0.14)" : "transparent"}; color: ${on ? C.onBrand : C.onDeep2}; ${TS.label}; text-decoration: none">${ico(icon, 18)}<span style="flex: 1 1 0">${label}</span>${count ? `<span style="padding: 0 8px; border-radius: ${R.full}; background: ${C.attention}; color: ${C.ink}; ${TS.caption}; font-weight: 600">${count}</span>` : ""}</a>`;
}
export function shell(o) {
  const role = o.role ?? "ГИП";
  const obj = o.object === null ? null : { ...OBJ, ...(o.object ?? {}) };
  const counts = o.counts ?? {};
  const objNav = obj
    ? `<div style="display: flex; flex-direction: column; gap: 2px"><a href="Objects.dc.html" style="display: flex; flex-direction: column; gap: 2px; padding: 12px; border-radius: ${R.md}; background: rgba(255, 255, 255, 0.08); color: ${C.onBrand}; text-decoration: none; margin-bottom: 8px"><span style="${TS.caption}; font-family: ${MONO}; color: ${C.onDeep2}">${obj.code} · стадия «${STAGES[obj.stage]}»</span><span style="display: flex; align-items: center; gap: 8px; ${TS.label}"><span style="flex: 1 1 0">${obj.name}</span>${ico("chevrons-up-down", 16)}</span></a>${OBJECT_NAV.filter((n) => ROLE_NAV[role].includes(n[0])).sort((a, b) => ROLE_NAV[role].indexOf(a[0]) - ROLE_NAV[role].indexOf(b[0])).map((n) => navItem(n, o.active, counts[n[0]])).join("")}</div>`
    : "";
  const company = COMPANY_NAV.filter((n) => n[0] !== "people" || role === "ГИП").map((n) => navItem(n, o.active, counts[n[0]])).join("");
  const aiOn = o.active === "ai";
  const aiLink = `<a href="AiDesk.dc.html" ${aiOn ? 'aria-current="page"' : ""} style="display: flex; align-items: center; gap: 12px; padding: 8px 12px; border-radius: ${R.md}; background: ${aiOn ? "rgba(255, 255, 255, 0.2)" : "rgba(255, 255, 255, 0.08)"}; border: 1px solid rgba(255, 255, 255, 0.16); color: ${C.onBrand}; text-decoration: none"><span style="display: inline-flex; width: 32px; height: 32px; border-radius: ${R.full}; background: ${C.onBrand}; color: ${C.brandDeep}; align-items: center; justify-content: center; flex: none">${ico("sparkles", 16)}</span><span style="flex: 1 1 0; min-width: 0"><span style="display: block; ${TS.label}">${AI}</span><span style="display: block; ${TS.caption}; color: ${C.onDeep2}">готовит, вы утверждаете</span></span>${(counts.ai ?? 3) ? `<span style="padding: 0 8px; border-radius: ${R.full}; background: ${C.attention}; color: ${C.ink}; ${TS.caption}; font-weight: 600">${counts.ai ?? 3}</span>` : ""}</a>`;
  const rail = `<nav aria-label="Разделы" style="flex: 1 1 248px; max-width: 100%; box-sizing: border-box; background: ${C.brandDeep}; color: ${C.onBrand}; padding: 16px 12px; display: flex; flex-direction: column; gap: 16px"><div style="display: flex; align-items: center; gap: 8px; padding: 4px 8px">${markOnDeep()}<span style="font-size: 18px; line-height: 26px; font-weight: 600; letter-spacing: -0.01em">Каркас</span></div>${aiLink}<div style="display: flex; flex-direction: column; gap: 2px">${company}</div>${objNav}<div style="flex: 1 1 0"></div><div style="display: flex; align-items: center; gap: 12px; padding: 8px; border-top: 1px solid rgba(255, 255, 255, 0.16)">${avatar(ME[role], 32)}<div style="min-width: 0"><div style="${TS.label}">${ME[role]}</div><div style="${TS.caption}; color: ${C.onDeep2}">${o.roleLabel ?? ME_LABEL[role]}</div></div></div></nav>`;
  const crumbs = (o.crumbs ?? (obj ? ["Объекты", `${obj.code} ${obj.name}`] : [])).map((c) => `<span style="white-space: nowrap">${c}</span>`).join(`<span aria-hidden="true">/</span>`);
  const top = `<div style="display: flex; align-items: center; gap: 8px; min-height: 44px; flex-wrap: wrap"><div style="display: flex; flex-wrap: wrap; gap: 4px 8px; ${TS.bodySm}; color: ${C.ink2}; flex: 1 1 320px; min-width: 0">${crumbs}</div><a href="Assistant.dc.html" style="flex: 0 1 380px; min-width: 240px; box-sizing: border-box; display: flex; align-items: center; gap: 8px; height: 40px; padding: 0 12px; border: 1px solid ${C.lineStrong}; border-radius: ${R.md}; background: ${C.surface}; color: ${C.ink2}; ${TS.bodySm}; text-decoration: none"><span style="display: inline-flex; color: ${C.brand}">${ico("sparkles", 18)}</span><span style="flex: 1 1 0">Поручить ИИ-ГИП или спросить</span><span style="display: inline-flex; color: ${C.ink3}">${ico("mic", 16)}</span></a><a href="Notifications.dc.html" aria-label="Уведомления: 3 новых" style="position: relative; display: inline-flex; width: 44px; height: 44px; align-items: center; justify-content: center; color: ${C.ink2}">${ico("bell", 20)}<span style="position: absolute; top: 6px; right: 4px; min-width: 16px; height: 16px; border-radius: ${R.full}; background: ${C.attention}; color: ${C.ink}; ${TS.caption}; font-weight: 600; text-align: center">3</span></a></div>`;
  const head = `<div style="display: flex; align-items: center; gap: 12px; flex-wrap: wrap"><div style="flex: 1 1 320px; min-width: 0">${tx("h1", o.title, C.ink, "", "h1")}${o.sub ? tx("body", o.sub, C.ink2, "margin-top: 4px") : ""}</div>${[].concat(o.actions ?? []).join("")}</div>`;
  const main = `<main style="flex: 999 1 560px; min-width: 0; box-sizing: border-box; padding: 16px 32px 48px"><div style="max-width: 1200px; margin: 0 auto; display: flex; flex-direction: column; gap: 24px">${top}${head}${[].concat(o.body).join("")}</div></main>`;
  return `<div style="position: relative; display: flex; flex-wrap: wrap; min-height: ${o.minH ? `${o.minH}px` : "100vh"}; background: ${C.ground}; color: ${C.ink}; font-family: ${SANS}">${rail}${main}${o.overlay ?? ""}</div>`;
}
// Slide-over for creating and editing a record without losing the page behind it.
export const sheet = (title, body, actions, sub = "") =>
  `<div style="position: absolute; inset: 0; background: ${C.scrim}"></div><aside role="dialog" aria-label="${title}" style="position: absolute; top: 0; right: 0; bottom: 0; width: 480px; max-width: 100%; box-sizing: border-box; background: ${C.surface}; box-shadow: ${SHADOW}; display: flex; flex-direction: column"><div style="display: flex; align-items: flex-start; gap: 12px; padding: 20px 24px; border-bottom: 1px solid ${C.line}"><div style="flex: 1 1 0">${tx("h2", title, C.ink, "", "h2")}${sub ? tx("bodySm", sub, C.ink2, "margin-top: 2px") : ""}</div>${iconBtn("x", "Закрыть")}</div><div style="flex: 1 1 0; padding: 24px; display: flex; flex-direction: column; gap: 16px">${[].concat(body).join("")}</div><div style="display: flex; gap: 12px; justify-content: flex-end; padding: 16px 24px; border-top: 1px solid ${C.line}; flex-wrap: wrap">${[].concat(actions).join("")}</div></aside>`;
// Dialog: confirmation only.
export const dialog = (title, body, actions) =>
  `<div style="position: absolute; inset: 0; background: ${C.scrim}; display: flex; align-items: flex-start; justify-content: center; padding: 120px 16px 16px; box-sizing: border-box"><div role="alertdialog" aria-label="${title}" style="width: 520px; max-width: 100%; box-sizing: border-box; background: ${C.surface}; border-radius: ${R.lg}; box-shadow: ${SHADOW}; padding: 24px; display: flex; flex-direction: column; gap: 16px">${tx("h2", title, C.ink, "", "h2")}${[].concat(body).join("")}<div style="display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap">${[].concat(actions).join("")}</div></div></div>`;

// ---------- layout 2: the cabinet (client, contractor, public check, sign-in) ----------
export function cabinet(o) {
  const bar = `<header style="background: ${C.surface}; border-bottom: 1px solid ${C.line}"><div style="max-width: ${o.wide ? 1080 : 720}px; margin: 0 auto; padding: 12px 24px; display: flex; align-items: center; gap: 12px; flex-wrap: wrap">${MARK_SVG(32)}<span style="font-size: 18px; line-height: 26px; font-weight: 600; letter-spacing: -0.01em">Каркас</span><div style="flex: 1 1 0"></div>${o.who ? tx("bodySm", o.who, C.ink2) : ""}</div></header>`;
  const nav = o.tabs ? `<div style="max-width: ${o.wide ? 1080 : 720}px; margin: 0 auto; padding: 0 24px; box-sizing: border-box">${tabs(o.tabs, o.tab ?? 0)}</div>` : "";
  return `<div style="position: relative; min-height: 100vh; background: ${C.ground}; color: ${C.ink}; font-family: ${SANS}">${bar}${nav}<main style="max-width: ${o.wide ? 1080 : 720}px; margin: 0 auto; padding: 32px 24px 64px; box-sizing: border-box; display: flex; flex-direction: column; gap: 24px">${[].concat(o.body).join("")}</main>${o.overlay ?? ""}</div>`;
}

// ---------- the same workspace on a phone ----------
const PHONE_TABS = {
  "Прораб": [["Сегодня", "sun", "PhoneToday"], ["Стройка", "hard-hat", "PhoneTask"], ["Модель", "box", "PhoneModel"], ["Замечания", "message-square", "PhoneIssueNew"], ["Ещё", "menu", "PhoneToday"]],
  "Надзор": [["Сегодня", "sun", "PhoneToday"], ["Стройка", "hard-hat", "PhoneAccept"], ["Модель", "box", "PhoneModel"], ["Замечания", "message-square", "PhoneIssueNew"], ["Ещё", "menu", "PhoneToday"]],
};
export function phone(o) {
  const tabsBar = o.role
    ? `<nav aria-label="Разделы" style="display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); background: ${C.surface}; border-top: 1px solid ${C.line}">${PHONE_TABS[o.role].map(([l, i, f], k) => `<a href="${f}.dc.html" ${k === o.tab ? 'aria-current="page"' : ""} style="display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; height: 56px; color: ${k === o.tab ? C.brand : C.ink2}; ${TS.caption}; text-decoration: none">${ico(i, 20)}${l}</a>`).join("")}</nav>`
    : "";
  const bar = o.plain
    ? `<header style="display: flex; align-items: center; gap: 8px; padding: 8px 16px; background: ${C.surface}; border-bottom: 1px solid ${C.line}">${MARK_SVG(28)}<span style="${TS.h3}">Каркас</span>${spacer()}${tx("caption", o.who ?? "", C.ink2)}</header>`
    : `<header style="display: flex; align-items: center; gap: 4px; padding: 4px 8px 4px 4px; background: ${C.brandDeep}; color: ${C.onBrand}">${o.back ? `<a href="${o.back}.dc.html" aria-label="Назад" style="display: inline-flex; width: 44px; height: 44px; align-items: center; justify-content: center; color: ${C.onBrand}">${ico("chevron-left", 22)}</a>` : `<span style="display: inline-flex; width: 44px; height: 44px; align-items: center; justify-content: center">${markOnDeep(26)}</span>`}<div style="flex: 1 1 0; min-width: 0"><div style="${TS.label}">${o.title}</div><div style="${TS.caption}; color: ${C.onDeep2}">${o.sub ?? `${OBJ.code} · ${OBJ.name}`}</div></div><span style="display: inline-flex; width: 44px; height: 44px; align-items: center; justify-content: center">${ico("bell", 20)}</span></header>`;
  return `<div style="position: relative; width: 390px; min-height: 844px; box-sizing: border-box; display: flex; flex-direction: column; background: ${C.ground}; color: ${C.ink}; font-family: ${SANS}">${bar}<main style="flex: 1 1 0; padding: 16px; display: flex; flex-direction: column; gap: 16px">${[].concat(o.body).join("")}</main>${o.sticky ? `<div style="padding: 12px 16px; background: ${C.surface}; border-top: 1px solid ${C.line}; display: flex; flex-direction: column; gap: 8px">${[].concat(o.sticky).join("")}</div>` : ""}${tabsBar}${o.overlay ?? ""}</div>`;
}

// ---------- artboards ----------
export const BOARDS = [];
export function board(file, title, page, w, html, o = {}) {
  BOARDS.push({ file: `${file}.dc.html`, title, page, w, html, fixed: !!o.fixed, interactive: o.interactive !== false && !o.fixed });
}
const FONTS = `<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&amp;family=JetBrains+Mono:wght@500&amp;display=swap" rel="stylesheet">`;
const CSS = `body{margin:0;background:${C.ground}}\na{color:${C.brand}}a:hover{color:${C.brandStrong}}\n.t{border-collapse:separate;border-spacing:0;overflow:clip}`;
export const dcHtml = (b, h) => `<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>${b.title}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
${FONTS}
<style>
${CSS}
</style>
</helmet>
${b.html}
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{"$preview":{"width":${b.w},"height":${h}}}'>
class Component extends DCLogic {
renderVals() {
return {};
}
}
</script>
</body>
</html>
`;
export const twinHtml = (b) =>
  `<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>${b.title}</title>${FONTS.replace(/&amp;/g, "&")}<style>${CSS}</style></head><body>${b.html}</body></html>`;
