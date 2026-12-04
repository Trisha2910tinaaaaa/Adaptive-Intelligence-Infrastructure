export const escapeHtml = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export const fmtNum = (v, d = 0) =>
  v === null || v === undefined || Number.isNaN(v) ? "-" : Number(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });

export const fmtPct = (v, d = 0) => (v === null || v === undefined ? "-" : `${(v * 100).toFixed(d)}%`);
export const fmtMs = (v) => (v === null || v === undefined ? "-" : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${v.toFixed(v < 10 ? 2 : 0)} ms`);
export const fmtCost = (v) => (v === null || v === undefined ? "-" : `$${Number(v).toFixed(v > 0 && v < 0.01 ? 5 : 4)}`);

export const TIER_NAMES = ["Deterministic", "Classical ML", "Small model", "LLM"];
export const tierBadge = (tier) =>
  tier === null || tier === undefined
    ? '<span class="badge badge-neutral">-</span>'
    : `<span class="badge badge-t${tier}"><span class="dot"></span>${TIER_NAMES[tier]}</span>`;

const STATUS_TONE = { completed: "success", failed: "danger", running: "primary", pending: "neutral", awaiting_approval: "warning", skipped: "neutral" };
export const statusBadge = (s) =>
  `<span class="badge badge-${STATUS_TONE[s] || "neutral"}"><span class="dot ${["running", "pending", "awaiting_approval"].includes(s) ? "dot-pulse" : ""}"></span>${escapeHtml(
    String(s).replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())
  )}</span>`;

export const readJson = (id) => {
  const el = document.getElementById(id);
  if (!el) return null;
  try {
    return JSON.parse(el.textContent);
  } catch {
    return null;
  }
};
