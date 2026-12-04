import { post } from "../api.js";
import { getLenis, revealIn, reducedMotion } from "../animations.js";
import { renderDag } from "../components/dag.js";
import { escapeHtml, fmtCost, fmtMs, statusBadge, tierBadge } from "../components/format.js";
import { toast } from "../components/toast.js";
import { clearErrors, setBusy, setFieldError } from "../forms.js";

const form = document.getElementById("task-form");
const textarea = form.querySelector("#input_text");
const counter = form.querySelector("[data-counter]");
const resultPanel = document.getElementById("result-panel");
const queryOutput = document.getElementById("query-output");
const idle = document.getElementById("state-idle");
const result = document.getElementById("state-result");
const runBtn = document.getElementById("run-btn");
const previewBtn = document.getElementById("preview-btn");
const gsap = window.gsap;

// ------------------------------------------------------------------ composer behaviour
const updateCounter = () => (counter.textContent = `${textarea.value.length} / 8000`);
textarea.addEventListener("input", () => {
  updateCounter();
  if (textarea.value.trim().length >= 3) setFieldError(form, "input_text", null);
});
updateCounter();

form.querySelectorAll("[data-example]").forEach((chip) =>
  chip.addEventListener("click", () => {
    textarea.value = chip.dataset.example;
    updateCounter();
    textarea.focus();
    if (gsap && !reducedMotion()) gsap.fromTo(textarea, { scale: 0.99 }, { scale: 1, duration: 0.4, ease: "back.out(2)" });
  })
);

textarea.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") form.requestSubmit();
});

function payload() {
  return {
    input_text: textarea.value.trim(),
    dataset_id: form.dataset_id.value || null,
    policy: "adaptive",
    options: { cache: true, escalation: true, feedback: true },
  };
}

function validate() {
  clearErrors(form);
  if (textarea.value.trim().length < 3) {
    setFieldError(form, "input_text", "Describe the task in at least a few words.");
    textarea.focus();
    return false;
  }
  return true;
}

// ------------------------------------------------------------------ stage animation while running
let stageTimer = null;
const SPIN = '<svg class="h-4 w-4 animate-spin text-primary" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-opacity=".25" stroke-width="3"/><path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>';
const CHECK = '<svg class="h-4 w-4 text-success" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';

function setStage(active) {
  idle.querySelectorAll("[data-stage]").forEach((li) => {
    const i = Number(li.dataset.stage);
    const icon = li.querySelector("[data-stage-icon]");
    li.querySelector("[data-stage-state]").innerHTML = i < active ? CHECK : i === active ? SPIN : "";
    li.classList.toggle("bg-surface-2/70", i === active);
    icon.classList.toggle("border-primary/50", i === active);
    icon.classList.toggle("text-primary", i === active);
  });
}

function startStages() {
  result.hidden = true;
  idle.hidden = false;
  let i = 0;
  setStage(0);
  if (gsap && !reducedMotion()) gsap.fromTo(idle, { opacity: 0.6 }, { opacity: 1, duration: 0.3 });
  stageTimer = setInterval(() => setStage(Math.min(++i, 5)), 380);
}

function stopStages(done) {
  clearInterval(stageTimer);
  setStage(done ? 6 : -1);
}

// ------------------------------------------------------------------ rendering
const tierOf = (s) => (s.capability ? s.capability.tier : null);

function decisionsHtml(decisions) {
  return decisions
    .map((d) => {
      const tone = d.outcome === "success" ? "text-success" : d.outcome === "error" ? "text-danger" : "text-warning";
      return `<li class="flex gap-2"><span class="font-mono text-caption uppercase ${tone}">${escapeHtml(d.kind)}</span>
        <span class="text-caption text-muted"><span class="font-mono text-ink">${escapeHtml(d.capability_key)}</span> · ${escapeHtml(d.reason)}</span></li>`;
    })
    .join("");
}

function candidatesHtml(decisions) {
  const first = decisions.find((d) => d.candidates && d.candidates.length);
  if (!first) return "";
  const rows = first.candidates
    .map((c) => `<tr><td data-label="Method">${escapeHtml(c.name)}</td><td data-label="Tier">${tierBadge(c.tier)}</td>
      <td data-label="Match" class="font-mono">${c.match.toFixed(2)}</td><td data-label="History" class="font-mono">${c.history.toFixed(2)}</td>
      <td data-label="Est. cost" class="font-mono">${fmtCost(c.est_cost)}</td><td data-label="Utility" class="font-mono">${c.utility.toFixed(3)}</td></tr>`)
    .join("");
  return `<div class="table-wrap mt-3"><table class="data-table table-stack text-caption"><thead><tr><th>Candidate</th><th>Tier</th><th>Match</th><th>History</th><th>Est. cost</th><th>Utility</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function subtaskHtml(s) {
  const tier = tierOf(s);
  const conf = s.confidence === null ? "-" : s.confidence.toFixed(2);
  const note = s.output && s.output.note ? `<p class="alert alert-warning mt-3 text-caption">${escapeHtml(s.output.note)}</p>` : "";
  return `<details class="group card overflow-hidden" data-subtask>
    <summary class="flex cursor-pointer list-none items-start gap-3 p-4 transition-colors hover:bg-surface-2/50">
      <span class="mt-1 h-8 w-1 shrink-0 rounded-full ${tier === null ? "bg-subtle" : `bg-t${tier}`}"></span>
      <span class="min-w-0 flex-1">
        <span class="flex flex-wrap items-center gap-2"><span class="font-mono text-caption text-subtle">${s.node_key.toUpperCase()}</span>${statusBadge(s.status)}${tierBadge(tier)}${s.cache_hit ? '<span class="badge badge-primary">cache hit</span>' : ""}</span>
        <span class="mt-1.5 block text-label font-medium">${escapeHtml(s.description)}</span>
        <span class="mt-1 block text-caption text-muted">${escapeHtml(s.intent)} → ${escapeHtml(s.capability ? s.capability.name : "no method")} · conf ${conf} · ${fmtMs(s.latency_ms)}</span>
      </span>
      <svg class="mt-1 h-4 w-4 shrink-0 text-subtle transition-transform duration-300 group-open:rotate-180" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 9l6 6 6-6"/></svg>
    </summary>
    <div class="border-t border-line p-4">
      ${s.output_text ? `<pre class="code-block whitespace-pre-wrap">${escapeHtml(s.output_text)}</pre>` : `<p class="alert alert-danger text-caption">${escapeHtml(s.error || "No output")}</p>`}
      ${note}
      <p class="eyebrow mt-4">Decision log</p>
      <ul class="mt-2 space-y-1.5">${decisionsHtml(s.decisions)}</ul>
      ${candidatesHtml(s.decisions)}
    </div>
  </details>`;
}

function scrollToResult(target = resultPanel, block = "start") {
  if (!target) return;
  if (block === "nearest") {
    target.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "nearest" });
    return;
  }
  const lenis = getLenis();
  if (lenis) {
    lenis.scrollTo(target, { offset: -88 });
  } else {
    target.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  }
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text || "");
    toast("Copied to clipboard", "success", { timeout: 2000 });
  } catch {
    toast("Copy failed - select the text manually.", "error");
  }
}

function outputBodyHtml(task, id, extraClass = "") {
  if (task.status === "awaiting_approval") {
    return `<div class="alert alert-warning text-label"><div><p class="font-medium">Paused for human approval</p><p class="mt-1 text-caption text-muted">A step would send personal data to Gemini. <a href="/approvals" class="text-primary hover:underline">Review it in Approvals</a> or open the <a href="/tasks/${task.id}" class="text-primary hover:underline">task trace</a>.</p></div></div>`;
  }
  const classes = `whitespace-pre-wrap font-sans text-body leading-relaxed ${extraClass}`.trim();
  return `<pre id="${id}" class="${classes}" data-lenis-prevent>${escapeHtml(task.final_output || task.error || "No output returned.")}</pre>`;
}

function clearInlineOutput() {
  if (!queryOutput) return;
  queryOutput.hidden = true;
  queryOutput.innerHTML = "";
}

function renderInlineLoading() {
  if (!queryOutput) return;
  queryOutput.innerHTML = `
    <div class="flex items-center gap-2.5 text-label text-muted">
      ${SPIN}
      <span>Running task…</span>
    </div>`;
  queryOutput.hidden = false;
}

function renderInlineError(message) {
  if (!queryOutput) return;
  queryOutput.innerHTML = `
    <div class="alert alert-danger text-caption">
      <span>${escapeHtml(message || "Task execution failed.")}</span>
    </div>`;
  queryOutput.hidden = false;
  revealIn(queryOutput);
}

function renderInlineOutput(task) {
  if (!queryOutput) return;
  queryOutput.innerHTML = `
    <div class="space-y-3" data-anim>
      <div class="flex flex-wrap items-center gap-2">
        <p class="eyebrow">Output</p>
        ${statusBadge(task.status)}
        ${tierBadge(task.max_tier)}
        <span class="font-mono text-caption text-subtle">#${task.id}</span>
        <div class="ml-auto flex items-center gap-1">
          ${task.final_output ? `<button type="button" class="btn btn-ghost btn-sm" id="copy-inline-result-btn">Copy</button>` : ""}
          <a href="/tasks/${task.id}" class="btn btn-ghost btn-sm">Trace</a>
        </div>
      </div>
      ${outputBodyHtml(task, "query-final-output", "code-block max-h-72 overflow-y-auto")}
    </div>`;
  queryOutput.hidden = false;
  document.getElementById("copy-inline-result-btn")?.addEventListener("click", () => copyText(task.final_output));
  revealIn(queryOutput.querySelectorAll("[data-anim]"));
}

function renderResult(task) {
  const ev = task.evaluation;
  const tierInfo = Object.fromEntries(task.subtasks.map((s) => [s.node_key, { label: s.description, tier: tierOf(s), status: s.status, intent: s.intent }]));
  result.innerHTML = `
    <div class="card overflow-hidden" data-anim>
      <div class="flex flex-wrap items-center gap-3 border-b border-line px-5 py-4">
        ${statusBadge(task.status)}
        ${tierBadge(task.max_tier)}
        ${ev ? `<span class="badge ${ev.passed ? "badge-success" : "badge-danger"}">${ev.passed ? "Evaluation passed" : "Evaluation did not pass"}</span>` : ""}
        <span class="font-mono text-caption text-subtle">#${task.id} · ${escapeHtml(task.domain || "")} · ${escapeHtml(task.intent || "")}</span>
        <a href="/tasks/${task.id}" class="btn btn-ghost btn-sm ml-auto">Full trace <svg class="btn-icon h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6"/></svg></a>
      </div>
      <div class="border-b border-line p-5">
        <div class="mb-2 flex items-center justify-between gap-2">
          <p class="eyebrow">Result</p>
          ${task.final_output ? `<button type="button" class="btn btn-ghost btn-sm" id="copy-result-btn">Copy</button>` : ""}
        </div>
        ${outputBodyHtml(task, "console-final-output")}
      </div>
      <dl class="grid grid-cols-2 gap-px bg-line sm:grid-cols-4">
        ${[["Quality", ev ? ev.quality.toFixed(2) : "-"], ["Latency", fmtMs(task.total_latency_ms)], ["Cost", fmtCost(task.total_cost)], ["LLM calls", ev ? ev.llm_calls : "-"]]
          .map(([k, v]) => `<div class="bg-surface px-5 py-4"><dt class="kpi-label">${k}</dt><dd class="mt-1 font-mono text-h3">${v}</dd></div>`).join("")}
      </dl>
    </div>
    <div class="card mt-4 p-5" data-anim>
      <div class="flex items-center justify-between"><p class="section-title">Workflow DAG</p><span class="font-mono text-caption text-subtle">${task.subtasks.length} step(s)</span></div>
      <div class="mt-4 overflow-x-auto" data-lenis-prevent id="dag-view"></div>
    </div>
    <div class="mt-4 space-y-3" id="subtasks">${task.subtasks.map(subtaskHtml).join("")}</div>`;
  idle.hidden = true;
  result.hidden = false;
  renderInlineOutput(task);
  document.getElementById("copy-result-btn")?.addEventListener("click", () => copyText(task.final_output));
  try {
    renderDag(document.getElementById("dag-view"), dagFrom(task.subtasks), tierInfo);
  } catch (err) {
    console.warn("DAG render failed", err);
  }
  revealIn(result.querySelectorAll("[data-anim], [data-subtask]"));
  scrollToResult(queryOutput, "nearest");
}

function dagFrom(subtasks) {
  const keys = subtasks.map((s) => s.node_key);
  const edges = subtasks.flatMap((s) => (s.depends_on || []).map((d) => [d, s.node_key]));
  const level = {};
  const depth = (k) => (level[k] ??= Math.max(0, ...(subtasks.find((s) => s.node_key === k)?.depends_on || []).map((d) => depth(d) + 1)));
  keys.forEach(depth);
  const levels = [];
  keys.forEach((k) => (levels[level[k]] ||= []).push(k));
  return { nodes: keys, edges, levels };
}

function renderPreview(plan) {
  const a = plan.analysis;
  const info = Object.fromEntries(plan.subtasks.map((s) => [s.key, { label: s.text, sub: s.intent }]));
  result.innerHTML = `
    <div class="card card-pad" data-anim>
      <div class="flex flex-wrap items-center gap-2"><span class="badge badge-primary">Plan preview</span><span class="text-caption text-muted">Nothing has been executed yet.</span></div>
      <dl class="mt-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div><dt class="kpi-label">Intent</dt><dd class="mt-1 text-label font-medium">${escapeHtml(a.intent)}</dd><dd class="font-mono text-caption text-subtle">p = ${a.intent_confidence.toFixed(2)}</dd></div>
        <div><dt class="kpi-label">Domain</dt><dd class="mt-1 text-label font-medium">${escapeHtml(a.domain)}</dd></div>
        <div><dt class="kpi-label">Complexity</dt><dd class="mt-1 text-label font-medium">${a.complexity.toFixed(2)} · ${escapeHtml(a.complexity_level)}</dd></div>
        <div><dt class="kpi-label">Subtasks</dt><dd class="mt-1 text-label font-medium">${plan.subtasks.length}</dd></div>
      </dl>
      <p class="eyebrow mt-6">Intent distribution (top 5)</p>
      <ul class="mt-2 space-y-1.5">${Object.entries(a.intent_distribution).map(([k, v]) => `
        <li class="grid grid-cols-[8rem_1fr_3rem] items-center gap-3 text-caption"><span class="truncate text-muted">${escapeHtml(k)}</span>
        <span class="meter"><span class="bg-primary" style="transform: scaleX(${v})"></span></span><span class="text-right font-mono">${v.toFixed(2)}</span></li>`).join("")}</ul>
      ${plan.notes.length ? `<p class="alert alert-info mt-5 text-caption">${plan.notes.map(escapeHtml).join("<br>")}</p>` : ""}
    </div>
    <div class="card mt-4 p-5" data-anim><p class="section-title">Planned workflow</p><div class="mt-4 overflow-x-auto" data-lenis-prevent id="dag-view"></div></div>`;
  idle.hidden = true;
  result.hidden = false;
  try {
    renderDag(document.getElementById("dag-view"), plan.dag, info);
  } catch (err) {
    console.warn("DAG preview render failed", err);
  }
  revealIn(result.querySelectorAll("[data-anim]"));
  scrollToResult();
}

// ------------------------------------------------------------------ actions
function handleError(err) {
  stopStages(false);
  if (err.field === "input_text") setFieldError(form, "input_text", err.message);
  renderInlineError(err.message);
  toast(err.message, "error");
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!validate()) return;
  setBusy(runBtn, true);
  startStages();
  renderInlineLoading();
  try {
    const res = await post("/api/tasks", payload());
    stopStages(true);
    renderResult(res.data);
    const t = res.data;
    toast(t.status === "completed" ? `Task #${t.id} completed` : t.status === "awaiting_approval" ? `Task #${t.id} is waiting for human approval` : `Task #${t.id} finished with issues`,
      t.status === "completed" ? "success" : "warning");
  } catch (err) {
    handleError(err);
  } finally {
    setBusy(runBtn, false);
  }
});

previewBtn.addEventListener("click", async () => {
  if (!validate()) return;
  clearInlineOutput();
  setBusy(previewBtn, true);
  try {
    const res = await post("/api/analyze", payload());
    renderPreview(res.data);
  } catch (err) {
    handleError(err);
  } finally {
    setBusy(previewBtn, false);
  }
});
