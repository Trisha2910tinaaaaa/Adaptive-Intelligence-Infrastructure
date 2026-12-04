// Runs synchronously in <head>: applies the saved theme and enables motion classes before first paint.
(function () {
  var root = document.documentElement;
  try {
    var saved = localStorage.getItem("aii-theme");
    if (saved === "light" || saved === "dark") root.setAttribute("data-theme", saved);
  } catch (e) { /* storage unavailable: keep server default */ }
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!reduce) root.classList.add("js-motion");
  // Fail-safe: never leave content hidden if the animation module fails to load.
  window.setTimeout(function () {
    if (!window.__aiiMotionReady) root.classList.remove("js-motion");
  }, 2500);
})();
