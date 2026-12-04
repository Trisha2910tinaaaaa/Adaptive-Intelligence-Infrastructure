import { del, patch } from "../api.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { clearErrors, setBusy, setFieldError } from "../forms.js";

const NUMERIC = ["cost_per_call", "cost_per_1k_input", "cost_per_1k_output", "est_latency_ms"];

document.querySelectorAll("[data-cap-form]").forEach((form) => {
  const save = async (body, btn) => {
    clearErrors(form);
    setBusy(btn, true);
    try {
      await patch(`/api/capabilities/${form.dataset.capForm}`, body);
      toast("Capability updated", "success", { timeout: 2000 });
    } catch (err) {
      if (err.field) setFieldError(form, err.field, err.message);
      toast(err.message, "error");
      return false;
    } finally {
      setBusy(btn, false);
    }
    return true;
  };
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const body = { enabled: form.enabled.checked };
    for (const k of NUMERIC) {
      const v = parseFloat(form[k].value);
      if (Number.isNaN(v) || v < 0) return setFieldError(form, k, "Enter a non-negative number.");
      body[k] = v;
    }
    save(body, form.querySelector('[type="submit"]'));
  });
  form.querySelector("[data-cap-toggle]")?.addEventListener("change", async (e) => {
    const ok = await save({ enabled: e.target.checked });
    if (!ok) e.target.checked = !e.target.checked;
  });
});

document.querySelectorAll("[data-plugin-form]").forEach((form) =>
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = form.querySelector('[type="submit"]');
    setBusy(btn, true);
    try {
      await patch(`/api/plugins/${form.dataset.pluginForm}`, { enabled: form.enabled.checked, keywords: form.keywords.value });
      toast("Plugin updated", "success", { timeout: 2000 });
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  })
);

async function danger(selector, opts, url, done) {
  document.querySelector(selector)?.addEventListener("click", async () => {
    if (!(await confirmDialog(opts))) return;
    try {
      const res = await del(url);
      toast(done(res.data.deleted), "success");
      setTimeout(() => location.reload(), 600);
    } catch (err) {
      toast(err.message, "error");
    }
  });
}
danger("[data-reset-stats]", { title: "Reset the feedback store?", text: "All routing statistics are deleted and the router will start from neutral priors.", confirmLabel: "Reset" },
  "/api/routing-stats", (n) => `Deleted ${n} statistics`);
danger("[data-clear-cache]", { title: "Clear the result cache?", text: "Cached subtask results are removed; equivalent tasks will execute again.", confirmLabel: "Clear cache" },
  "/api/cache", (n) => `Removed ${n} cache entries`);
