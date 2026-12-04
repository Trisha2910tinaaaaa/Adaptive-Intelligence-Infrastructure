// Micro-interactions: animated tabs indicator (layout-aware), spotlight cards, magnetic buttons, dropdowns, copy.
import { reducedMotion } from "../animations.js";
import { toast } from "./toast.js";

export function initTabs(root = document) {
  root.querySelectorAll("[data-tabs]").forEach((tabs) => {
    const buttons = [...tabs.querySelectorAll('[role="tab"]')];
    let indicator = tabs.querySelector(".tab-indicator");
    if (!indicator) {
      indicator = document.createElement("span");
      indicator.className = "tab-indicator";
      indicator.setAttribute("aria-hidden", "true");
      tabs.prepend(indicator);
    }
    const move = (btn, animate = true) => {
      const props = { x: btn.offsetLeft - 4, width: btn.offsetWidth };
      if (window.gsap && animate && !reducedMotion()) window.gsap.to(indicator, { ...props, duration: 0.45, ease: "back.out(1.2)" });
      else Object.assign(indicator.style, { transform: `translateX(${props.x}px)`, width: `${props.width}px` });
    };
    const select = (btn, animate = true) => {
      buttons.forEach((b) => {
        const on = b === btn;
        b.setAttribute("aria-selected", String(on));
        b.tabIndex = on ? 0 : -1;
        const panel = document.getElementById(b.getAttribute("aria-controls"));
        if (panel) {
          panel.hidden = !on;
          if (on && animate && window.gsap && !reducedMotion())
            window.gsap.fromTo(panel, { y: 8, opacity: 0 }, { y: 0, opacity: 1, duration: 0.4, ease: "expo.out" });
        }
      });
      move(btn, animate);
      tabs.dispatchEvent(new CustomEvent("tabchange", { detail: btn.dataset.value || btn.id }));
    };
    indicator.style.left = "4px";
    buttons.forEach((btn, i) => {
      btn.addEventListener("click", () => select(btn));
      btn.addEventListener("keydown", (e) => {
        const dir = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!dir) return;
        const next = buttons[(i + dir + buttons.length) % buttons.length];
        next.focus();
        select(next);
      });
    });
    const initial = buttons.find((b) => b.getAttribute("aria-selected") === "true") || buttons[0];
    if (initial) requestAnimationFrame(() => select(initial, false));
    window.addEventListener("resize", () => {
      const cur = buttons.find((b) => b.getAttribute("aria-selected") === "true");
      if (cur) move(cur, false);
    });
  });
}

export function initSpotlight(root = document) {
  if (window.matchMedia("(hover: none)").matches) return;
  root.querySelectorAll(".spotlight").forEach((card) =>
    card.addEventListener("pointermove", (e) => {
      const r = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${e.clientX - r.left}px`);
      card.style.setProperty("--my", `${e.clientY - r.top}px`);
    })
  );
}

export function initMagnetic(root = document) {
  if (reducedMotion() || !window.gsap || window.matchMedia("(hover: none)").matches) return;
  root.querySelectorAll("[data-magnetic]").forEach((el) => {
    const strength = parseFloat(el.dataset.magnetic) || 0.25;
    const xTo = window.gsap.quickTo(el, "x", { duration: 0.6, ease: "elastic.out(1, 0.4)" });
    const yTo = window.gsap.quickTo(el, "y", { duration: 0.6, ease: "elastic.out(1, 0.4)" });
    el.addEventListener("pointermove", (e) => {
      const r = el.getBoundingClientRect();
      xTo((e.clientX - (r.left + r.width / 2)) * strength);
      yTo((e.clientY - (r.top + r.height / 2)) * strength);
    });
    el.addEventListener("pointerleave", () => (xTo(0), yTo(0)));
  });
}

export function initDropdowns(root = document) {
  root.querySelectorAll("[data-dropdown]").forEach((wrap) => {
    const btn = wrap.querySelector("[data-dropdown-trigger]");
    const menu = wrap.querySelector(".dropdown-menu");
    const set = (open) => {
      menu.classList.toggle("is-open", open);
      btn.setAttribute("aria-expanded", String(open));
      if (open && window.gsap && !reducedMotion())
        window.gsap.fromTo(menu, { y: -6, opacity: 0, scale: 0.98 }, { y: 0, opacity: 1, scale: 1, duration: 0.25, ease: "back.out(1.6)" });
    };
    btn.addEventListener("click", (e) => (e.stopPropagation(), set(!menu.classList.contains("is-open"))));
    document.addEventListener("click", (e) => !wrap.contains(e.target) && set(false));
    wrap.addEventListener("keydown", (e) => e.key === "Escape" && (set(false), btn.focus()));
  });
}

export function initCopyButtons(root = document) {
  root.querySelectorAll("[data-copy]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const target = document.querySelector(btn.dataset.copy);
      try {
        await navigator.clipboard.writeText(target?.innerText || "");
        toast("Copied to clipboard", "success", { timeout: 2000 });
      } catch {
        toast("Copy failed - select the text manually.", "error");
      }
    })
  );
}
