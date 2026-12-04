// Motion system: GSAP timelines + ScrollTrigger reveals + Lenis smooth scroll + page transitions.
// Framer-Motion-inspired defaults: short, spring-like easing, staggered children, opacity + transform only.
const gsap = window.gsap;
const ScrollTrigger = window.ScrollTrigger;
const Lenis = window.Lenis;

export const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
export const EASE = { out: "expo.out", spring: "back.out(1.6)", soft: "power3.out" };
let lenis = null;

export function getLenis() {
  return lenis;
}

function initLenis() {
  if (!Lenis || reducedMotion()) return;
  lenis = new Lenis({ duration: 1.05, easing: (t) => 1 - Math.pow(1 - t, 3.2), smoothWheel: true, touchMultiplier: 1.2 });
  lenis.on("scroll", ScrollTrigger.update);
  gsap.ticker.add((time) => lenis.raf(time * 1000));
  gsap.ticker.lagSmoothing(0);
  // Anchor links scroll through Lenis so ScrollTrigger stays in sync.
  document.addEventListener("click", (e) => {
    const a = e.target.closest('a[href*="#"]');
    if (!a) return;
    const url = new URL(a.href, location.href);
    if (url.pathname !== location.pathname || !url.hash) return;
    const target = document.querySelector(url.hash);
    if (!target) return;
    e.preventDefault();
    lenis.scrollTo(target, { offset: -72 });
    history.replaceState(null, "", url.hash);
  });
}

/** Split an element's text into word spans for staggered reveals (ReactBits "SplitText"-style). */
export function splitWords(el) {
  if (el.dataset.split === "done") return el.querySelectorAll(".split-word > span");
  const walk = (node) => {
    [...node.childNodes].forEach((child) => {
      if (child.nodeType === 3) {
        const frag = document.createDocumentFragment();
        child.textContent.split(/(\s+)/).forEach((part) => {
          if (!part) return;
          if (/^\s+$/.test(part)) return frag.appendChild(document.createTextNode(part));
          const outer = document.createElement("span");
          outer.className = "split-word inline-block overflow-hidden align-bottom pb-[0.08em] -mb-[0.08em]";
          const inner = document.createElement("span");
          inner.className = "inline-block will-change-transform";
          inner.textContent = part;
          outer.appendChild(inner);
          frag.appendChild(outer);
        });
        child.replaceWith(frag);
      } else if (child.nodeType === 1) walk(child);
    });
  };
  el.setAttribute("aria-label", el.textContent.trim());
  walk(el);
  el.dataset.split = "done";
  return el.querySelectorAll(".split-word > span");
}

function pageEntrance() {
  const tl = gsap.timeline({ defaults: { ease: EASE.out, duration: 0.7 } });
  tl.fromTo(".page-transition", { opacity: 1 }, { opacity: 0, duration: 0.35, ease: "power2.out" }, 0);
  const nav = document.querySelector("[data-public-nav], [data-app-topbar]");
  if (nav) tl.from(nav, { y: -16, opacity: 0, duration: 0.55 }, 0.05);
  document.querySelectorAll("[data-split]").forEach((el) => {
    tl.from(splitWords(el), { yPercent: 110, opacity: 0, stagger: 0.035, duration: 0.8 }, 0.12);
  });
  const reveals = [...document.querySelectorAll("[data-reveal]")];
  if (reveals.length) {
    tl.fromTo(reveals, { y: 14, opacity: 0 }, { y: 0, opacity: 1, stagger: 0.05, duration: 0.6, clearProps: "transform" }, 0.15);
  }
  return tl;
}

function scrollReveals() {
  const items = document.querySelectorAll("[data-reveal-scroll]");
  if (!items.length) return;
  ScrollTrigger.batch(items, {
    start: "top 88%",
    once: true,
    onEnter: (batch) =>
      gsap.fromTo(batch, { y: 24, opacity: 0 }, { y: 0, opacity: 1, stagger: 0.07, duration: 0.75, ease: EASE.out, clearProps: "transform" }),
  });
}

/** Count-up numbers: <span data-count="1234" data-decimals="1" data-suffix="%"> */
export function animateCounters(root = document) {
  root.querySelectorAll("[data-count]").forEach((el) => {
    const end = parseFloat(el.dataset.count);
    if (Number.isNaN(end)) return;
    const decimals = parseInt(el.dataset.decimals || "0", 10);
    const fmt = (v) => v.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) + (el.dataset.suffix || "");
    if (reducedMotion()) {
      el.textContent = fmt(end);
      return;
    }
    const state = { v: 0 };
    gsap.to(state, {
      v: end, duration: 1.2, ease: "power2.out",
      scrollTrigger: { trigger: el, start: "top 95%", once: true },
      onUpdate: () => (el.textContent = fmt(state.v)),
    });
  });
}

/** Meters animate their scaleX from 0 when scrolled into view. */
function animateMeters() {
  document.querySelectorAll(".meter > span").forEach((bar) => {
    const target = bar.style.transform || "scaleX(1)";
    gsap.fromTo(bar, { transform: "scaleX(0)" }, { transform: target, duration: 1, ease: EASE.soft, scrollTrigger: { trigger: bar, start: "top 95%", once: true } });
  });
}

function pageTransitions() {
  const overlay = document.querySelector(".page-transition");
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (a.target === "_blank" || a.hasAttribute("download") || a.dataset.noTransition !== undefined) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || url.pathname === location.pathname || /\.(pdf|csv)$/.test(url.pathname)) return;
    e.preventDefault();
    gsap.to(overlay, { opacity: 1, duration: 0.18, ease: "power1.in", onComplete: () => (location.href = a.href) });
  });
  // Restore when navigating back via bfcache.
  window.addEventListener("pageshow", (e) => e.persisted && gsap.set(overlay, { opacity: 0 }));
}

export function initMotion() {
  window.__aiiMotionReady = true;
  if (!gsap) {
    document.documentElement.classList.remove("js-motion");
    return;
  }
  gsap.registerPlugin(ScrollTrigger);
  if (reducedMotion()) {
    document.documentElement.classList.remove("js-motion");
    document.querySelectorAll("[data-count]").forEach((el) => animateCounters(el.parentElement));
    return;
  }
  initLenis();
  pageEntrance();
  scrollReveals();
  animateCounters();
  animateMeters();
  pageTransitions();
}

/** Reveal freshly injected content (results panels etc.). */
export function revealIn(elements, { stagger = 0.06, y = 12 } = {}) {
  const list = elements instanceof Element ? [elements] : [...elements];
  if (!list.length) return;
  if (reducedMotion() || !gsap) {
    list.forEach((el) => (el.style.opacity = 1));
    return;
  }
  gsap.fromTo(list, { y, opacity: 0 }, { y: 0, opacity: 1, stagger, duration: 0.55, ease: EASE.out, clearProps: "transform" });
}
