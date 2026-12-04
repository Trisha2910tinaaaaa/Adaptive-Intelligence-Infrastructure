// Accessible modal with focus trap and spring transitions; promise-based confirm dialog.
import { reducedMotion, getLenis } from "../animations.js";

let lastFocus = null;

function focusables(root) {
  return [...root.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])')];
}

export function openModal(root) {
  lastFocus = document.activeElement;
  root.classList.add("is-open");
  getLenis()?.stop();
  const panel = root.querySelector("[data-modal-panel]");
  const backdrop = root.querySelector(".modal-backdrop");
  if (window.gsap && !reducedMotion()) {
    window.gsap.fromTo(backdrop, { opacity: 0 }, { opacity: 1, duration: 0.2 });
    window.gsap.fromTo(panel, { y: 24, scale: 0.97, opacity: 0 }, { y: 0, scale: 1, opacity: 1, duration: 0.45, ease: "back.out(1.4)" });
  }
  const trap = (e) => {
    if (e.key === "Escape") closeModal(root);
    if (e.key !== "Tab") return;
    const f = focusables(panel);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) (e.preventDefault(), f[f.length - 1].focus());
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) (e.preventDefault(), f[0].focus());
  };
  root._trap = trap;
  document.addEventListener("keydown", trap);
  setTimeout(() => (panel.querySelector("[autofocus]") || focusables(panel)[0])?.focus(), 30);
}

export function closeModal(root) {
  const finish = () => {
    root.classList.remove("is-open");
    getLenis()?.start();
    lastFocus?.focus?.();
  };
  document.removeEventListener("keydown", root._trap);
  const panel = root.querySelector("[data-modal-panel]");
  if (window.gsap && !reducedMotion()) {
    window.gsap.to(panel, { y: 12, opacity: 0, scale: 0.98, duration: 0.18, ease: "power2.in", onComplete: finish });
    window.gsap.to(root.querySelector(".modal-backdrop"), { opacity: 0, duration: 0.18 });
  } else finish();
}

export function initModals() {
  document.querySelectorAll("[data-modal-open]").forEach((btn) =>
    btn.addEventListener("click", () => openModal(document.getElementById(btn.dataset.modalOpen)))
  );
  document.querySelectorAll(".modal-root").forEach((root) =>
    root.querySelectorAll("[data-modal-close]").forEach((el) => el.addEventListener("click", () => closeModal(root)))
  );
}

/** confirmDialog({title, text, confirmLabel}) -> Promise<boolean> */
export function confirmDialog({ title = "Are you sure?", text = "", confirmLabel = "Confirm" } = {}) {
  const root = document.getElementById("confirm-modal");
  root.querySelector("#confirm-title").textContent = title;
  root.querySelector("#confirm-text").textContent = text;
  const ok = root.querySelector("#confirm-ok");
  ok.textContent = confirmLabel;
  return new Promise((resolve) => {
    let settled = false;
    const done = (value) => {
      if (settled) return;
      settled = true;
      ok.removeEventListener("click", onOk);
      root.querySelectorAll("[data-modal-close]").forEach((el) => el.removeEventListener("click", onCancel));
      closeModal(root);
      resolve(value);
    };
    const onOk = () => done(true);
    const onCancel = () => done(false);
    ok.addEventListener("click", onOk);
    root.querySelectorAll("[data-modal-close]").forEach((el) => el.addEventListener("click", onCancel));
    openModal(root);
    const esc = (e) => {
      if (e.key === "Escape") {
        document.removeEventListener("keydown", esc);
        done(false);
      }
    };
    document.addEventListener("keydown", esc);
  });
}
