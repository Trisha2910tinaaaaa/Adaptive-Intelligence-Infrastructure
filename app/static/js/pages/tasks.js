import { del } from "../api.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";

// Filters submit automatically (debounced search) - real server-side filtering.
const form = document.getElementById("task-filters");
let timer;
form?.addEventListener("input", (e) => {
  clearTimeout(timer);
  const delay = e.target.name === "q" ? 350 : 0;
  timer = setTimeout(() => form.requestSubmit(), delay);
});
form?.addEventListener("submit", () => {
  // Drop empty params to keep URLs clean.
  form.querySelectorAll("input, select").forEach((el) => {
    if (!el.value || (el.type === "checkbox" && !el.checked)) el.disabled = true;
  });
});

document.querySelectorAll("[data-delete-task]").forEach((btn) =>
  btn.addEventListener("click", async () => {
    const id = btn.dataset.deleteTask;
    const ok = await confirmDialog({ title: `Delete task #${id}?`, text: "Its subtasks, routing decisions and evaluation will be permanently removed.", confirmLabel: "Delete task" });
    if (!ok) return;
    try {
      await del(`/api/tasks/${id}`);
      const row = document.querySelector(`[data-row="${id}"]`);
      if (window.gsap) window.gsap.to(row, { opacity: 0, x: -12, duration: 0.25, onComplete: () => row.remove() });
      else row.remove();
      toast(`Task #${id} deleted`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  })
);
