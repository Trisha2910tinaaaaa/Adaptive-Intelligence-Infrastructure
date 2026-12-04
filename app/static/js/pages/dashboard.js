import { get } from "../api.js";
import { makeChart, token, tierColors } from "../components/charts.js";
import { readJson, TIER_NAMES } from "../components/format.js";
import { toast } from "../components/toast.js";
import { setBusy } from "../forms.js";

let data = readJson("dashboard-data");
const charts = [];

function relativeTimes() {
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  document.querySelectorAll("time[data-relative]").forEach((el) => {
    const then = new Date(el.getAttribute("datetime") + "Z");
    const mins = Math.round((then - Date.now()) / 60000);
    el.textContent = Math.abs(mins) < 60 ? rtf.format(mins, "minute") : Math.abs(mins) < 1440 ? rtf.format(Math.round(mins / 60), "hour") : rtf.format(Math.round(mins / 1440), "day");
  });
}

function build() {
  charts.forEach((c) => c?.chart?.destroy());
  charts.length = 0;
  charts.push(
    makeChart(document.getElementById("chart-series"), () => ({
      type: "line",
      data: {
        labels: data.series.map((d) => d.date.slice(5)),
        datasets: [{
          label: "Tasks", data: data.series.map((d) => d.tasks), borderColor: token("primary"), borderWidth: 2, tension: 0.35, fill: true,
          backgroundColor: (ctx) => {
            const { chart } = ctx;
            if (!chart.chartArea) return token("primary", 0.1);
            const g = chart.ctx.createLinearGradient(0, chart.chartArea.top, 0, chart.chartArea.bottom);
            g.addColorStop(0, token("primary", 0.28));
            g.addColorStop(1, token("primary", 0));
            return g;
          },
          pointRadius: 0, pointHoverRadius: 4,
        }],
      },
      options: { plugins: { legend: { display: false } }, scales: { y: { ticks: { precision: 0 } } }, interaction: { intersect: false, mode: "index" } },
    })),
    makeChart(document.getElementById("chart-tiers"), () => ({
      type: "doughnut",
      data: { labels: TIER_NAMES, datasets: [{ data: data.tiers.counts, backgroundColor: tierColors(0.9), borderColor: token("surface"), borderWidth: 3, hoverOffset: 6 }] },
      options: { cutout: "72%", plugins: { legend: { display: false } } },
    })),
    makeChart(document.getElementById("chart-latency"), () => ({
      type: "bar",
      data: { labels: ["T0", "T1", "T2", "T3"], datasets: [{ label: "ms", data: data.tiers.latency_ms, backgroundColor: tierColors(0.8), borderRadius: 8, maxBarThickness: 36 }] },
      options: { plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => (c.raw === null ? "no data" : `${c.raw.toFixed(1)} ms`) } } } },
    })),
    makeChart(document.getElementById("chart-quality"), () => ({
      type: "bar",
      data: {
        labels: data.quality_trend.map((d) => `#${d.task_id}`),
        datasets: [{ label: "Quality", data: data.quality_trend.map((d) => d.quality), borderRadius: 6, maxBarThickness: 22,
          backgroundColor: data.quality_trend.map((d) => (d.quality >= 0.6 ? token("success", 0.75) : token("danger", 0.7))) }],
      },
      options: { plugins: { legend: { display: false } }, scales: { y: { max: 1 } } },
    }))
  );
}

if (data && data.kpis.tasks > 0) build();
relativeTimes();

document.querySelector("[data-refresh]")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  setBusy(btn, true);
  try {
    const res = await get("/api/dashboard");
    if (res.data.kpis.tasks !== data.kpis.tasks) {
      location.reload(); // structure changed (e.g. first task): re-render server-side
      return;
    }
    data = res.data;
    build();
    toast("Dashboard refreshed", "success", { timeout: 1800 });
  } catch (err) {
    toast(err.message, "error");
  } finally {
    setBusy(btn, false);
  }
});
