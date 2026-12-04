import { del, post } from "../api.js";
import { makeChart, token } from "../components/charts.js";
import { renderDag } from "../components/dag.js";
import { readJson } from "../components/format.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { setBusy } from "../forms.js";

const data = readJson("task-data");

const nodeInfo = Object.fromEntries(
  data.nodes.map((s) => [s.node_key, { label: s.description, tier: s.capability ? s.capability.tier : null, status: s.status, intent: s.intent }])
);
const dagEl = document.getElementById("dag-view");
renderDag(dagEl, data.dag, nodeInfo);
dagEl.addEventListener("click", (e) => {
  const node = e.target.closest("[data-node]");
  if (!node) return;
  const st = data.nodes.find((s) => s.node_key === node.dataset.node);
  document.getElementById(`subtask-${st.id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
});
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => renderDag(dagEl, data.dag, nodeInfo), 200);
});

const ev = data.evaluation;
if (ev) {
  const vals = [ev.quality, ev.reliability, ev.details.robustness, ev.safety];
  makeChart(document.getElementById("eval-radar"), () => ({
    type: "radar",
    data: {
      labels: ["Quality", "Reliability", "Robustness", "Safety"],
      datasets: [{ data: vals.map((v) => (v === null || v === undefined ? 0 : v)), backgroundColor: token("primary", 0.18), borderColor: token("primary"), borderWidth: 2, pointRadius: 3, pointBackgroundColor: token("primary") }],
    },
    options: {
      plugins: { legend: { display: false } },
      scales: { r: { min: 0, max: 1, ticks: { display: false, stepSize: 0.25 }, grid: { color: token("line") }, angleLines: { color: token("line") }, pointLabels: { color: token("muted"), font: { family: "Geist", size: 11 } } } },
    },
  }));
}

// Feedback votes -> feedback store
document.querySelectorAll("[data-feedback]").forEach((wrap) =>
  wrap.querySelectorAll("[data-vote]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try {
        await post(`/api/subtasks/${wrap.dataset.feedback}/feedback`, { value: Number(btn.dataset.vote) });
        wrap.querySelectorAll("[data-vote]").forEach((b) => {
          const on = b === btn;
          b.setAttribute("aria-pressed", String(on));
          b.classList.toggle("text-success", on && b.dataset.vote === "1");
          b.classList.toggle("text-danger", on && b.dataset.vote === "-1");
        });
        if (window.gsap) window.gsap.fromTo(btn, { scale: 0.8 }, { scale: 1, duration: 0.5, ease: "back.out(3)" });
        toast("Feedback recorded - routing statistics updated", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    })
  )
);

// Intent corrections -> classifier training examples
document.querySelectorAll("[data-intent-form]").forEach((wrap) => {
  const btn = wrap.querySelector("[data-intent-save]");
  btn.addEventListener("click", async () => {
    setBusy(btn, true);
    try {
      await post(`/api/subtasks/${wrap.dataset.intentForm}/intent`, { intent: wrap.querySelector("select").value });
      toast("Label saved - the intent classifier retrains on the next request", "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });
});

document.querySelectorAll("[data-rerun]").forEach((btn) =>
  btn.addEventListener("click", async () => {
    toast("Re-running task…", "info", { timeout: 2000 });
    try {
      const res = await post(`/api/tasks/${data.id}/rerun`, { policy: btn.dataset.rerun });
      location.href = `/tasks/${res.data.id}`;
    } catch (err) {
      toast(err.message, "error");
    }
  })
);

document.querySelector("[data-delete]")?.addEventListener("click", async () => {
  const ok = await confirmDialog({ title: `Delete task #${data.id}?`, text: "This permanently removes the task, its trace and evaluation.", confirmLabel: "Delete" });
  if (!ok) return;
  try {
    await del(`/api/tasks/${data.id}`);
    location.href = "/tasks";
  } catch (err) {
    toast(err.message, "error");
  }
});
