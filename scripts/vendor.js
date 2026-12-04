// Copies the browser builds of third-party libraries into app/static/vendor so the
// application runs fully offline (no CDN dependency during demos/vivas).
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const out = path.join(root, "app", "static", "vendor");

const files = [
  ["node_modules/gsap/dist/gsap.min.js", "gsap.min.js"],
  ["node_modules/gsap/dist/ScrollTrigger.min.js", "ScrollTrigger.min.js"],
  ["node_modules/lenis/dist/lenis.min.js", "lenis.min.js"],
  ["node_modules/three/build/three.module.min.js", "three.module.min.js"],
  ["node_modules/three/build/three.core.min.js", "three.core.min.js"],
  ["node_modules/chart.js/dist/chart.umd.min.js", "chart.umd.min.js"],
];

fs.mkdirSync(out, { recursive: true });
for (const [src, dest] of files) {
  fs.copyFileSync(path.join(root, src), path.join(out, dest));
  console.log(`vendored ${dest}`);
}
