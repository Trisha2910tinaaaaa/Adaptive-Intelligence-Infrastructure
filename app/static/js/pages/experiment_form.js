import { post, put } from "../api.js";
import { revealIn } from "../animations.js";
import { readJson } from "../components/format.js";
import { toast } from "../components/toast.js";
import { clearErrors, setBusy, setFieldError } from "../forms.js";

const { initial, datasets } = readJson("exp-data");
const form = document.getElementById("exp-form");
const rows = document.getElementById("task-rows");
const tpl = document.getElementById("task-row-tpl");
const MAX = 50;

function renumber() {
  [...rows.children].forEach((li, i) => (li.querySelector("[data-index]").textContent = i + 1));
  const n = rows.children.length;
  const variants = form.querySelectorAll('input[name="variants"]:checked').length;
  const repeats = Math.max(1, Math.min(5, parseInt(form.repeats.value || "1", 10)));
  form.querySelector("[data-run-count]").textContent = `${n} task(s) × ${variants} variant(s) × ${repeats} = ${n * variants * repeats} runs`;
}

function addRow(task = {}) {
  if (rows.children.length >= MAX) return toast(`At most ${MAX} benchmark tasks.`, "warning");
  const li = tpl.content.firstElementChild.cloneNode(true);
  const sel = li.querySelector('[data-f="dataset_id"]');
  datasets.forEach((d) => sel.add(new Option(d.name, d.id)));
  li.querySelector('[data-f="input_text"]').value = task.input_text || "";
  li.querySelector('[data-f="expected_output"]').value = task.expected_output || "";
  sel.value = task.dataset_id || "";
  li.querySelector("[data-remove]").addEventListener("click", () => {
    li.remove();
    renumber();
  });
  rows.appendChild(li);
  renumber();
  revealIn(li, { y: 8 });
  return li;
}

document.getElementById("add-task").addEventListener("click", () => addRow()?.querySelector("textarea").focus());
document.getElementById("bulk-add").addEventListener("click", () => {
  const bulk = document.getElementById("bulk");
  const lines = bulk.value.split("\n").map((l) => l.trim()).filter(Boolean);
  // Replace a single empty starter row.
  if (rows.children.length === 1 && !rows.querySelector("textarea").value.trim()) rows.innerHTML = "";
  lines.forEach((line) => {
    const [text, expected] = line.split(/\s*=>\s*/);
    addRow({ input_text: text, expected_output: expected || "" });
  });
  bulk.value = "";
});
form.addEventListener("change", renumber);
form.repeats.addEventListener("input", renumber);

if (initial) {
  form.elements.namedItem("name").value = initial.name;
  form.description.value = initial.description;
  form.repeats.value = initial.repeats;
  form.querySelectorAll('input[name="variants"]').forEach((cb) => (cb.checked = initial.variants.includes(cb.value)));
  initial.benchmark_tasks.forEach(addRow);
} else {
  ["What is 18% of 2400?=>432", "Convert 10 km to miles", "Find the mean of 4, 8, 15, 16, 23, 42=>18"].forEach((s) => {
    const [t, e] = s.split("=>");
    addRow({ input_text: t, expected_output: e || "" });
  });
}
renumber();

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearErrors(form);
  const body = {
    name: form.elements.namedItem("name").value.trim(),
    description: form.description.value.trim(),
    repeats: parseInt(form.repeats.value || "1", 10),
    variants: [...form.querySelectorAll('input[name="variants"]:checked')].map((c) => c.value),
    tasks: [...rows.children].map((li) => ({
      input_text: li.querySelector('[data-f="input_text"]').value.trim(),
      expected_output: li.querySelector('[data-f="expected_output"]').value.trim(),
      dataset_id: li.querySelector('[data-f="dataset_id"]').value || null,
    })).filter((t) => t.input_text),
  };
  let bad = false;
  if (body.name.length < 3) (setFieldError(form, "name", "Name must be 3-160 characters."), (bad = true));
  if (!body.variants.length) (setFieldError(form, "variants", "Select at least one variant."), (bad = true));
  if (!body.tasks.length) (setFieldError(form, "tasks", "Add at least one benchmark task."), (bad = true));
  if (!(body.repeats >= 1 && body.repeats <= 5)) (setFieldError(form, "repeats", "Repeats must be between 1 and 5."), (bad = true));
  if (bad) return;
  const btn = form.querySelector('[type="submit"]');
  setBusy(btn, true);
  try {
    const id = form.dataset.expId;
    const res = id ? await put(`/api/experiments/${id}`, body) : await post("/api/experiments", body);
    location.href = `/experiments/${res.data.id}`;
  } catch (err) {
    if (err.field) setFieldError(form, err.field, err.message);
    toast(err.message, "error");
    setBusy(btn, false);
  }
});
