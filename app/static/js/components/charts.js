// Chart.js theming from the CSS design tokens; charts rebuild when the theme changes.
const registry = new Map(); // canvas -> {chart, build}

export function token(name, alpha = 1) {
  const raw = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
  const [r, g, b] = raw.split(/\s+/).map(Number);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

export const tierColors = (alpha = 1) => [0, 1, 2, 3].map((t) => token(`t${t}`, alpha));

function baseOptions() {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 900, easing: "easeOutQuart" },
    plugins: {
      legend: { labels: { color: token("muted"), font: { family: "Geist", size: 12 }, boxWidth: 10, boxHeight: 10, usePointStyle: true } },
      tooltip: {
        backgroundColor: token("surface"), titleColor: token("ink"), bodyColor: token("muted"), borderColor: token("line"),
        borderWidth: 1, padding: 10, cornerRadius: 10, titleFont: { family: "Geist", weight: "600" }, bodyFont: { family: "Geist Mono", size: 11 },
      },
    },
    scales: {
      x: { grid: { color: token("line", 0.5), drawTicks: false }, border: { display: false }, ticks: { color: token("subtle"), font: { family: "Geist Mono", size: 10.5 }, padding: 8 } },
      y: { grid: { color: token("line", 0.5), drawTicks: false }, border: { display: false }, ticks: { color: token("subtle"), font: { family: "Geist Mono", size: 10.5 }, padding: 8 }, beginAtZero: true },
    },
  };
}

function merge(a, b) {
  const out = { ...a };
  for (const [k, v] of Object.entries(b || {})) out[k] = v && typeof v === "object" && !Array.isArray(v) && typeof a[k] === "object" ? merge(a[k], v) : v;
  return out;
}

/** makeChart(canvas, () => ({type, data, options})) - builder re-runs on theme change. */
export function makeChart(canvas, builder) {
  if (!window.Chart || !canvas) return null;
  const previous = registry.get(canvas);
  previous?.chart?.destroy();
  const entry = { canvas, builder, chart: null };
  const build = () => {
    entry.chart?.destroy();
    const cfg = builder();
    const opts = merge(baseOptions(), cfg.options || {});
    if (cfg.type === "doughnut") delete opts.scales;
    if (cfg.type === "radar") opts.scales = cfg.options?.scales || {};
    entry.chart = new window.Chart(canvas, { ...cfg, options: opts });
  };
  entry.build = build;
  build();
  registry.set(canvas, entry);
  return entry;
}

window.addEventListener("aii:theme", () => registry.forEach((e) => e.build()));
