// SVG renderer for the workflow DAG. Columns = topological levels (rows on narrow screens).
import { escapeHtml, TIER_NAMES } from "./format.js";
import { reducedMotion } from "../animations.js";

const NODE_W = 210, NODE_H = 64, GAP_X = 70, GAP_Y = 22, PAD = 16;

export function renderDag(container, dag, nodeInfo = {}) {
  if (!container || !dag?.levels?.length) return;
  const vertical = container.clientWidth < 640;
  const levels = dag.levels;
  const maxPer = Math.max(...levels.map((l) => l.length));
  const pos = {};
  levels.forEach((level, li) => {
    level.forEach((key, ni) => {
      const offset = ((maxPer - level.length) * (vertical ? NODE_W + GAP_Y : NODE_H + GAP_Y)) / 2;
      pos[key] = vertical
        ? { x: PAD + offset + ni * (NODE_W + GAP_Y), y: PAD + li * (NODE_H + GAP_X) }
        : { x: PAD + li * (NODE_W + GAP_X), y: PAD + offset + ni * (NODE_H + GAP_Y) };
    });
  });
  const width = vertical ? PAD * 2 + maxPer * NODE_W + (maxPer - 1) * GAP_Y : PAD * 2 + levels.length * NODE_W + (levels.length - 1) * GAP_X;
  const height = vertical ? PAD * 2 + levels.length * NODE_H + (levels.length - 1) * GAP_X : PAD * 2 + maxPer * NODE_H + (maxPer - 1) * GAP_Y;

  const edges = dag.edges
    .map(([a, b]) => {
      const p = pos[a], q = pos[b];
      if (!p || !q) return "";
      const [x1, y1, x2, y2] = vertical
        ? [p.x + NODE_W / 2, p.y + NODE_H, q.x + NODE_W / 2, q.y]
        : [p.x + NODE_W, p.y + NODE_H / 2, q.x, q.y + NODE_H / 2];
      const d = vertical
        ? `M${x1},${y1} C${x1},${y1 + GAP_X / 2} ${x2},${y2 - GAP_X / 2} ${x2},${y2}`
        : `M${x1},${y1} C${x1 + GAP_X / 2},${y1} ${x2 - GAP_X / 2},${y2} ${x2},${y2}`;
      return `<path class="dag-edge" d="${d}" fill="none" style="stroke: rgb(var(--subtle)); stroke-opacity: .55; stroke-width: 1.5" marker-end="url(#dag-arrow)"/>`;
    })
    .join("");

  const nodes = Object.entries(pos)
    .map(([key, p]) => {
      const info = nodeInfo[key] || {};
      const tier = info.tier;
      const color = tier === undefined || tier === null ? "var(--subtle)" : `var(--t${tier})`;
      const label = escapeHtml((info.label || key).slice(0, 27)) + ((info.label || "").length > 27 ? "…" : "");
      const sub = escapeHtml(info.sub || (tier !== undefined && tier !== null ? TIER_NAMES[tier] : info.intent || ""));
      const status = info.status === "failed" || info.status === "skipped" ? "rgb(var(--danger))" : `rgb(${color})`;
      return `<g class="dag-node" transform="translate(${p.x},${p.y})" tabindex="0" role="button" data-node="${key}" aria-label="${key}: ${label}">
        <rect width="${NODE_W}" height="${NODE_H}" rx="12" style="fill: rgb(var(--surface)); stroke: ${status}; stroke-opacity: .7; stroke-width: 1.25"/>
        <rect x="0" y="0" width="4" height="${NODE_H}" rx="2" style="fill: ${status}"/>
        <text x="16" y="26" font-family="Geist Mono, monospace" font-size="10.5" style="fill: rgb(var(--subtle))">${key.toUpperCase()} · ${sub}</text>
        <text x="16" y="45" font-family="Geist, sans-serif" font-size="13" font-weight="500" style="fill: rgb(var(--ink))">${label}</text>
      </g>`;
    })
    .join("");

  container.innerHTML = `<svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" class="max-w-none" role="img" aria-label="Workflow graph with ${Object.keys(pos).length} subtasks">
    <defs><marker id="dag-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" style="fill: rgb(var(--subtle)); fill-opacity: .7"/></marker></defs>
    ${edges}${nodes}</svg>`;

  if (window.gsap && !reducedMotion()) {
    const gsap = window.gsap;
    container.querySelectorAll(".dag-edge").forEach((path) => {
      const len = path.getTotalLength();
      gsap.fromTo(path, { strokeDasharray: len, strokeDashoffset: len }, { strokeDashoffset: 0, duration: 0.9, ease: "power2.inOut", delay: 0.25 });
    });
    gsap.fromTo(container.querySelectorAll(".dag-node"), { opacity: 0, scale: 0.92, transformOrigin: "50% 50%" },
      { opacity: 1, scale: 1, stagger: 0.08, duration: 0.5, ease: "back.out(1.6)" });
  }
}
