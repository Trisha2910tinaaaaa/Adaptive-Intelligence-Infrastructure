import { del, get, post, upload } from "../api.js";
import { revealIn } from "../animations.js";
import { makeChart, tierColors } from "../components/charts.js";
import { escapeHtml, fmtNum } from "../components/format.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { clearErrors, setBusy, setFieldError } from "../forms.js";

// ------------------------------------------------------------- single prompt
const form = document.getElementById("opt-form");
const out = document.getElementById("opt-result");

const metricTile = (label, value, hint = "") =>
  `<div class="bg-surface px-4 py-4"><dt class="kpi-label">${label}</dt><dd class="mt-1 font-mono text-h3">${value}</dd>${hint ? `<dd class="text-caption text-subtle">${hint}</dd>` : ""}</div>`;

function renderSingle(r) {
  const c = r.consistency;
  let consistency = "";
  if (c) {
    consistency = c.available
      ? `<div class="card card-pad mt-4" data-anim><div class="flex flex-wrap items-center gap-2"><p class="section-title">Response-level consistency</p>
          <span class="badge ${c.success ? "badge-success" : "badge-danger"}">${c.success ? "Intent preserved" : "Possible intent loss"}</span></div>
          <p class="mt-1 text-caption text-muted">S = ${c.similarity.toFixed(3)} (${escapeHtml(c.metric)}) vs threshold ${c.threshold} · model ${escapeHtml(c.model)}</p>
          <div class="mt-4 grid gap-3 md:grid-cols-2"><div><p class="eyebrow mb-1">Answer to P</p><pre class="code-block max-h-56 overflow-auto whitespace-pre-wrap" data-lenis-prevent>${escapeHtml(c.answer_original)}</pre></div>
          <div><p class="eyebrow mb-1">Answer to P′</p><pre class="code-block max-h-56 overflow-auto whitespace-pre-wrap" data-lenis-prevent>${escapeHtml(c.answer_optimized)}</pre></div></div></div>`
      : `<p class="alert alert-warning mt-4 text-caption" data-anim>Consistency check unavailable: ${escapeHtml(c.reason)}</p>`;
  }
  out.innerHTML = `
    <div class="card overflow-hidden" data-anim>
      <div class="grid gap-px bg-line md:grid-cols-2">
        <div class="bg-surface p-5"><p class="eyebrow">Original · ${r.original_tokens} tokens</p><p class="mt-2 text-label leading-relaxed text-muted">${escapeHtml(r.original)}</p></div>
        <div class="bg-surface p-5"><div class="flex items-center justify-between"><p class="eyebrow">Optimised · ${r.optimized_tokens} tokens</p>
          <button class="btn btn-ghost btn-sm" data-copy-opt>Copy</button></div><p class="mt-2 font-medium leading-relaxed" id="opt-text">${escapeHtml(r.optimized)}</p></div>
      </div>
      <dl class="grid grid-cols-2 gap-px border-t border-line bg-line sm:grid-cols-4">
        ${metricTile("TRR", `${r.trr.toFixed(1)}%`, "Eq. 2")}
        ${metricTile("ROUGE-L", r.rouge_l.toFixed(3), "vs original")}
        ${metricTile("BLEU", r.bleu.toFixed(3), "vs original")}
        ${metricTile("Similarity", r.similarity.toFixed(3), escapeHtml(r.similarity_metric))}
      </dl>
      <div class="border-t border-line p-5">
        <p class="section-title">Estimated savings (Eq. 3: savings ≈ TRR × C<sub>input</sub>)</p>
        <div class="mt-3 grid gap-3 sm:grid-cols-3">
          <label class="text-caption text-muted">Input price (USD / 1M tokens)<input type="number" min="0" step="0.01" class="input mt-1" data-price placeholder="enter your provider's price"></label>
          <label class="text-caption text-muted">Requests per month<input type="number" min="0" step="1000" value="100000" class="input mt-1" data-volume></label>
          <div class="rounded-xl border border-line bg-surface-2/60 p-3"><p class="text-caption text-muted">Monthly input-cost saving</p><p class="mt-1 font-mono text-h3 text-t0" data-savings>-</p></div>
        </div>
        <p class="mt-2 text-caption text-subtle">Assumes linear token pricing, as in the paper. No price is assumed; enter your provider's rate.</p>
      </div>
    </div>${consistency}`;
  const price = out.querySelector("[data-price]");
  const volume = out.querySelector("[data-volume]");
  const savings = out.querySelector("[data-savings]");
  const recalc = () => {
    const p = parseFloat(price.value), v = parseFloat(volume.value);
    if (!(p >= 0) || !(v >= 0)) return (savings.textContent = "-");
    const saved = (r.original_tokens - r.optimized_tokens) * v * (p / 1e6);
    savings.textContent = `$${fmtNum(saved, 2)}`;
  };
  price.addEventListener("input", recalc);
  volume.addEventListener("input", recalc);
  out.querySelector("[data-copy-opt]").addEventListener("click", () =>
    navigator.clipboard.writeText(r.optimized).then(() => toast("Copied", "success", { timeout: 1500 }), () => toast("Copy failed", "error"))
  );
  revealIn(out.querySelectorAll("[data-anim]"));
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearErrors(form);
  const prompt = form.prompt.value.trim();
  if (prompt.length < 5) return setFieldError(form, "prompt", "Enter a prompt of at least a few words.");
  const btn = document.getElementById("opt-btn");
  setBusy(btn, true);
  try {
    const res = await post("/api/optimizer/optimize", { prompt, check_consistency: form.check_consistency.checked });
    renderSingle(res.data);
  } catch (err) {
    if (err.field) setFieldError(form, err.field, err.message);
    toast(err.message, "error");
  } finally {
    setBusy(btn, false);
  }
});

// ------------------------------------------------------------- batch
const batchForm = document.getElementById("batch-form");
const fileInput = document.getElementById("batch-file");
const dropzone = batchForm.querySelector("[data-dropzone]");
const batchOut = document.getElementById("batch-result");

fileInput.addEventListener("change", () => {
  batchForm.querySelector("[data-file-label]").textContent = fileInput.files[0]?.name || "Drop a CSV here or click to browse";
  setFieldError(batchForm, "file", null);
});
["dragenter", "dragover"].forEach((ev) => dropzone.addEventListener(ev, (e) => (e.preventDefault(), dropzone.classList.add("border-primary"))));
["dragleave", "drop"].forEach((ev) => dropzone.addEventListener(ev, (e) => (e.preventDefault(), dropzone.classList.remove("border-primary"))));
dropzone.addEventListener("drop", (e) => {
  if (e.dataTransfer.files.length) {
    fileInput.files = e.dataTransfer.files;
    fileInput.dispatchEvent(new Event("change"));
  }
});

function renderBatch(b) {
  const s = b.summary;
  const pct = (v) => (v === null || v === undefined ? "-" : `${v.toFixed(1)}%`);
  const n3 = (v) => (v === null || v === undefined ? "-" : v.toFixed(3));
  const domains = s.by_domain || [];
  batchOut.innerHTML = `
    <div class="card overflow-hidden" data-anim>
      <div class="flex flex-wrap items-center gap-2 border-b border-line px-5 py-4">
        <p class="section-title">${escapeHtml(b.filename)}</p><span class="badge badge-t2">${escapeHtml(b.method)}</span>
        <span class="font-mono text-caption text-subtle">${b.n_rows} prompts${s.truncated_to ? ` (limited to ${s.truncated_to})` : ""}</span>
        <a class="btn btn-secondary btn-sm ml-auto" href="/optimizer/batches/${b.id}.csv" data-no-transition>Download CSV</a>
      </div>
      <dl class="grid grid-cols-2 gap-px bg-line sm:grid-cols-4">
        ${metricTile("Mean TRR", pct(s.trr_mean))}
        ${metricTile("Similarity", n3(s.similarity_mean), escapeHtml(s.similarity_metric))}
        ${metricTile("ROUGE-L (vs ref.)", n3(s.rouge_l_ref_mean ?? null), s.rouge_l_ref_mean == null ? "no reference column" : "")}
        ${metricTile("BLEU (vs ref.)", n3(s.bleu_ref_mean ?? null))}
      </dl>
      <p class="border-t border-line px-5 py-3 text-caption text-subtle">Mean tokens ${n3(s.original_tokens_mean)} → ${n3(s.optimized_tokens_mean)} · tokenizer ${escapeHtml(s.tokenizer)} · ROUGE-L/BLEU vs original: ${n3(s.rouge_l_mean)} / ${n3(s.bleu_mean)}</p>
    </div>
    ${domains.length ? `<div class="card card-pad mt-4" data-anim><p class="section-title">Token reduction by domain</p><div class="mt-4 h-56"><canvas id="domain-chart"></canvas></div>
      <div class="table-wrap mt-4"><table class="data-table table-stack"><thead><tr><th>Domain</th><th>Prompts</th><th>Original</th><th>Optimised</th><th>Reduction</th></tr></thead><tbody>
      ${domains.map((d) => `<tr><td data-label="Domain">${escapeHtml(d.domain)}</td><td data-label="Prompts" class="font-mono">${d.n}</td><td data-label="Original" class="font-mono">${n3(d.original_tokens)}</td><td data-label="Optimised" class="font-mono">${n3(d.optimized_tokens)}</td><td data-label="Reduction" class="font-mono text-t0">${pct(d.trr)}</td></tr>`).join("")}
      </tbody></table></div></div>` : ""}`;
  if (domains.length)
    makeChart(document.getElementById("domain-chart"), () => ({
      type: "bar",
      data: { labels: domains.map((d) => d.domain), datasets: [{ label: "TRR %", data: domains.map((d) => d.trr), backgroundColor: domains.map((_, i) => tierColors(0.8)[i % 4]), borderRadius: 8, maxBarThickness: 44 }] },
      options: { plugins: { legend: { display: false } } },
    }));
  revealIn(batchOut.querySelectorAll("[data-anim]"));
}

batchForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!fileInput.files.length) return setFieldError(batchForm, "file", "Choose a CSV file.");
  if (!/\.csv$/i.test(fileInput.files[0].name)) return setFieldError(batchForm, "file", "Batch evaluation expects a .csv file.");
  if (fileInput.files[0].size > 10 * 1024 * 1024) return setFieldError(batchForm, "file", "The file exceeds 10 MB.");
  const btn = document.getElementById("batch-btn");
  setBusy(btn, true);
  batchOut.innerHTML = `<div class="card card-pad space-y-3"><div class="skeleton h-6 w-1/3"></div><div class="skeleton h-20"></div><div class="skeleton h-40"></div></div>`;
  try {
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    const res = await upload("/api/optimizer/batch", fd);
    const full = await get(`/api/optimizer/batches/${res.data.id}`);
    renderBatch(full.data);
    toast(`Evaluated ${res.data.n_rows} prompts`, "success");
  } catch (err) {
    batchOut.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message)}</div>`;
    if (err.field) setFieldError(batchForm, err.field, err.message);
    toast(err.message, "error");
  } finally {
    setBusy(btn, false);
  }
});

document.querySelectorAll("[data-load-batch]").forEach((btn) =>
  btn.addEventListener("click", async () => {
    try {
      renderBatch((await get(`/api/optimizer/batches/${btn.dataset.loadBatch}`)).data);
    } catch (err) {
      toast(err.message, "error");
    }
  })
);

async function removeRow(selector, url, label) {
  if (!(await confirmDialog({ title: `Delete this ${label}?`, text: "This cannot be undone.", confirmLabel: "Delete" }))) return;
  try {
    await del(url);
    document.querySelector(selector)?.remove();
    toast(`${label[0].toUpperCase() + label.slice(1)} deleted`, "success");
  } catch (err) {
    toast(err.message, "error");
  }
}
document.querySelectorAll("[data-delete-batch]").forEach((b) =>
  b.addEventListener("click", () => removeRow(`[data-batch-row="${b.dataset.deleteBatch}"]`, `/api/optimizer/batches/${b.dataset.deleteBatch}`, "batch"))
);
document.querySelectorAll("[data-delete-history]").forEach((b) =>
  b.addEventListener("click", () => removeRow(`[data-history-row="${b.dataset.deleteHistory}"]`, `/api/optimizer/${b.dataset.deleteHistory}`, "record"))
);
