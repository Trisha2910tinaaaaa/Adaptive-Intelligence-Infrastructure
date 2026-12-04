import { patch } from "../api.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { setBusy } from "../forms.js";

document.querySelectorAll("[data-approval]").forEach((card) =>
  card.querySelectorAll("[data-decision]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const decision = btn.dataset.decision;
      if (decision === "approve") {
        const ok = await confirmDialog({ title: "Approve this LLM call?", text: "The personal data in this step will be sent to the configured external LLM and the workflow will resume.", confirmLabel: "Approve and resume" });
        if (!ok) return;
      }
      setBusy(btn, true);
      try {
        const res = await patch(`/api/approvals/${card.dataset.approval}`, { decision, note: card.querySelector("textarea")?.value || "" });
        toast(`Request ${decision === "approve" ? "approved" : "rejected"}; task #${res.data.task.id} is now ${res.data.task.status.replace("_", " ")}`, "success");
        if (window.gsap) window.gsap.to(card, { opacity: 0, height: 0, marginTop: 0, paddingTop: 0, paddingBottom: 0, duration: 0.35, ease: "power2.in", onComplete: () => card.remove() });
        else card.remove();
      } catch (err) {
        toast(err.message, "error");
        setBusy(btn, false);
      }
    })
  )
);
