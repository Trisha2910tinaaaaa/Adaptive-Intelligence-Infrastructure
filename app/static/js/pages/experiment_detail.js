import { del, get, post } from "../api.js";
import { makeChart, tierColors, token } from "../components/charts.js";
import { readJson, TIER_NAMES } from "../components/format.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { setBusy } from "../forms.js";

const exp = readJson("exp-data");
const progressCard = document.getElementById("progress-card");
const bar = progressCard.querySelector("[data-progress-bar]");
const label = progressCard.querySelector("[data-progress-label]");

function charts(summary) {
  const variants = exp.variants.filter((v) => summary[v]);
  if (!variants.length) return;
  const labels = variants.map((v) => summary[v].label.replace("Baseline ", "").replace("Ablation · ", "− "));
  makeChart(document.getElementById("c-quality"), () => ({
    type: "bar",
    data: {
      labels,
      datasets: [
        { label: "Mean quality", data: variants.map((v) => summary[v].mean_quality), backgroundColor: token("primary", 0.8), borderRadius: 6, maxBarThickness: 26 },
        { label: "Pass rate", data: variants.map((v) => summary[v].pass_rate), backgroundColor: token("accent", 0.7), borderRadius: 6, maxBarThickness: 26 },
      ],
    },
    options: { scales: { y: { max: 1 } } },
  }));
  makeChart(document.getElementById("c-latency"), () => ({
    type: "bar",
    data: { labels, datasets: [{ label: "Mean latency (ms)", data: variants.map((v) => summary[v].mean_latency_ms), backgroundColor: token("t1", 0.75), borderRadius: 6, maxBarThickness: 32 }] },
    options: { indexAxis: "y", plugins: { legend: { display: false } } },
  }));
  makeChart(document.getElementById("c-tiers"), () => ({
    type: "bar",
    data: { labels, datasets: TIER_NAMES.map((n, t) => ({ label: n, data: variants.map((v) => summary[v].tier_counts[t]), backgroundColor: tierColors(0.85)[t], borderRadius: 4, maxBarThickness: 32 })) },
    options: { scales: { x: { stacked: true }, y: { stacked: true, ticks: { precision: 0 } } } },
  }));
}

if (exp.summary) charts(exp.summary);

async function poll() {
  try {
    const { data } = await get(`/api/experiments/${exp.id}`);
    bar.style.transform = `scaleX(${data.progress})`;
    label.textContent = `${Math.round(data.progress * 100)}%`;
    if (data.status === "running") return setTimeout(poll, 1500);
    toast(data.status === "completed" ? "Experiment completed" : `Experiment ${data.status}: ${data.error || ""}`, data.status === "completed" ? "success" : "error");
    setTimeout(() => location.reload(), 700);
  } catch (err) {
    toast(err.message, "error");
    setTimeout(poll, 4000);
  }
}
if (exp.status === "running") poll();

document.querySelector("[data-run]")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  if (exp.summary && !(await confirmDialog({ title: "Re-run this experiment?", text: "Previous runs and their task traces are replaced.", confirmLabel: "Re-run" }))) return;
  setBusy(btn, true);
  try {
    await post(`/api/experiments/${exp.id}/run`);
    progressCard.classList.remove("hidden");
    toast("Experiment started", "info");
    exp.status = "running";
    poll();
  } catch (err) {
    toast(err.message, "error");
    setBusy(btn, false);
  }
});

document.querySelector("[data-delete]")?.addEventListener("click", async () => {
  if (!(await confirmDialog({ title: "Delete this experiment?", text: "Benchmark tasks, runs and their traces are permanently removed.", confirmLabel: "Delete" }))) return;
  try {
    await del(`/api/experiments/${exp.id}`);
    location.href = "/experiments";
  } catch (err) {
    toast(err.message, "error");
  }
});
