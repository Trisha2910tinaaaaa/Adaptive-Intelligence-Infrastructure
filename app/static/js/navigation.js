// Sidebar drawer (mobile), navbar transformation on scroll, theme toggle.
import { reducedMotion } from "./animations.js";

function initSidebar() {
  const sidebar = document.getElementById("sidebar");
  if (!sidebar) return;
  const backdrop = document.querySelector("[data-sidebar-backdrop]");
  const openBtn = document.querySelector("[data-sidebar-open]");
  const gsap = window.gsap;
  const setOpen = (open) => {
    sidebar.classList.toggle("-translate-x-full", !open);
    backdrop.classList.toggle("hidden", !open);
    openBtn?.setAttribute("aria-expanded", String(open));
    document.body.style.overflow = open ? "hidden" : "";
    if (open) {
      if (gsap && !reducedMotion()) {
        gsap.fromTo(sidebar.querySelectorAll(".nav-link"), { x: -12, opacity: 0 }, { x: 0, opacity: 1, stagger: 0.025, duration: 0.4, ease: "expo.out" });
        gsap.fromTo(backdrop, { opacity: 0 }, { opacity: 1, duration: 0.25 });
      }
      sidebar.querySelector("a, button")?.focus();
    }
  };
  openBtn?.addEventListener("click", () => setOpen(true));
  backdrop?.addEventListener("click", () => setOpen(false));
  sidebar.querySelector("[data-sidebar-close]")?.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (e) => e.key === "Escape" && !sidebar.classList.contains("-translate-x-full") && window.innerWidth < 1024 && setOpen(false));
}

function initNavbarScroll() {
  const nav = document.querySelector("[data-public-nav]");
  if (!nav) return;
  const apply = () => {
    const scrolled = window.scrollY > 12;
    nav.classList.toggle("bg-bg/75", scrolled);
    nav.classList.toggle("backdrop-blur-xl", scrolled);
    nav.classList.toggle("border-b", scrolled);
    nav.classList.toggle("border-line/70", scrolled);
  };
  apply();
  window.addEventListener("scroll", apply, { passive: true });
}

function initThemeToggle() {
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const root = document.documentElement;
      const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try {
        localStorage.setItem("aii-theme", next);
      } catch {
        /* private mode */
      }
      window.dispatchEvent(new CustomEvent("aii:theme", { detail: next }));
    })
  );
}

export function initNavigation() {
  initSidebar();
  initNavbarScroll();
  initThemeToggle();
}
