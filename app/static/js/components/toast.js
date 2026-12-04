import { escapeHtml } from "./format.js";
import { reducedMotion } from "../animations.js";

const ICONS = {
  success: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  error: '<path d="M12 8v5M12 16.5h.01"/><circle cx="12" cy="12" r="9"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5h.01"/>',
  warning: '<path d="M12 3.5l9.5 16.5h-19L12 3.5z"/><path d="M12 10v4.5M12 17.5h.01"/>',
};
const TONE = { success: "text-success", error: "text-danger", danger: "text-danger", info: "text-primary", warning: "text-warning", message: "text-primary" };

export function toast(message, type = "info", { timeout = 4500 } = {}) {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const kind = type === "danger" ? "error" : type === "message" ? "info" : type;
  const el = document.createElement("div");
  el.className = "toast";
  el.setAttribute("role", kind === "error" ? "alert" : "status");
  el.innerHTML = `<svg class="mt-0.5 h-4 w-4 shrink-0 ${TONE[type] || "text-primary"}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[kind] || ICONS.info}</svg>
    <p class="flex-1 text-ink">${escapeHtml(message)}</p>
    <button class="-mr-1 rounded-md p-0.5 text-subtle hover:text-ink" aria-label="Dismiss"><svg class="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 6l12 12M18 6L6 18"/></svg></button>`;
  stack.appendChild(el);
  const gsap = window.gsap;
  const remove = () => {
    if (!el.isConnected) return;
    if (gsap && !reducedMotion()) gsap.to(el, { x: 24, opacity: 0, duration: 0.25, ease: "power2.in", onComplete: () => el.remove() });
    else el.remove();
  };
  if (gsap && !reducedMotion()) gsap.fromTo(el, { y: 16, opacity: 0, scale: 0.97 }, { y: 0, opacity: 1, scale: 1, duration: 0.45, ease: "back.out(1.6)" });
  el.querySelector("button").addEventListener("click", remove);
  if (timeout) setTimeout(remove, timeout);
}
