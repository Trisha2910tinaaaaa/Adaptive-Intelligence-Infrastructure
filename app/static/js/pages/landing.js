// Landing page: Three.js "routing field" hero + scroll-driven ladder and pipeline timeline.
import * as THREE from "../../vendor/three.module.min.js";
import { reducedMotion } from "../animations.js";

function cssColor(name) {
  const [r, g, b] = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim().split(/\s+/).map(Number);
  return new THREE.Color(r / 255, g / 255, b / 255);
}
const tierColor = (t) => cssColor(`t${t}`);

function initHero() {
  const canvas = document.getElementById("hero-canvas");
  if (!canvas) return;
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
  } catch {
    canvas.remove(); // WebGL unavailable: the static grid background remains
    return;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
  camera.position.set(0, 0, 11);
  const world = new THREE.Group();
  world.rotation.x = -0.95;
  scene.add(world);

  // Four orbit rings = four execution tiers; radius grows with cost.
  const rings = [];
  const ringPoints = [];
  for (let t = 0; t < 4; t++) {
    const radius = 1.5 + t * 1.0;
    const count = 46 + t * 22;
    const pos = new Float32Array(count * 3);
    const pts = [];
    for (let i = 0; i < count; i++) {
      const a = (i / count) * Math.PI * 2 + Math.random() * 0.05;
      const r = radius + (Math.random() - 0.5) * 0.18;
      const p = new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r, (Math.random() - 0.5) * 0.25);
      pos.set([p.x, p.y, p.z], i * 3);
      pts.push(p);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const mat = new THREE.PointsMaterial({ size: 0.055, color: tierColor(t), transparent: true, opacity: 0.85, depthWrite: false });
    const points = new THREE.Points(geo, mat);
    const circle = new THREE.LineLoop(
      new THREE.BufferGeometry().setFromPoints(Array.from({ length: 128 }, (_, i) => {
        const a = (i / 128) * Math.PI * 2;
        return new THREE.Vector3(Math.cos(a) * radius, Math.sin(a) * radius, 0);
      })),
      new THREE.LineBasicMaterial({ color: tierColor(t), transparent: true, opacity: 0.16 })
    );
    const ring = new THREE.Group();
    ring.add(points, circle);
    ring.userData.speed = 0.05 / (t + 1);
    world.add(ring);
    rings.push(ring);
    ringPoints.push(pts);
  }

  // Core = incoming task.
  const core = new THREE.Mesh(new THREE.SphereGeometry(0.22, 32, 32), new THREE.MeshBasicMaterial({ color: cssColor("primary") }));
  world.add(core);
  const halo = new THREE.Mesh(new THREE.RingGeometry(0.3, 0.34, 64), new THREE.MeshBasicMaterial({ color: cssColor("primary"), transparent: true, opacity: 0.4, side: THREE.DoubleSide }));
  world.add(halo);

  // Routing pulses travel from the core to a tier; cheap tiers are chosen far more often (deterministic-first).
  const PULSES = 26;
  const weights = [0.5, 0.25, 0.15, 0.1];
  const pulseGeo = new THREE.BufferGeometry();
  const pulsePos = new Float32Array(PULSES * 3);
  const pulseCol = new Float32Array(PULSES * 3);
  pulseGeo.setAttribute("position", new THREE.BufferAttribute(pulsePos, 3));
  pulseGeo.setAttribute("color", new THREE.BufferAttribute(pulseCol, 3));
  const pulseMat = new THREE.PointsMaterial({ size: 0.12, vertexColors: true, transparent: true, opacity: 0.95, depthWrite: false });
  world.add(new THREE.Points(pulseGeo, pulseMat));
  const pickTier = () => {
    let r = Math.random();
    for (let t = 0; t < 4; t++) if ((r -= weights[t]) <= 0) return t;
    return 0;
  };
  const pulses = Array.from({ length: PULSES }, () => ({ t: pickTier(), i: 0, p: Math.random(), speed: 0.004 + Math.random() * 0.006 }));
  pulses.forEach((p) => (p.i = Math.floor(Math.random() * ringPoints[p.t].length)));

  const resize = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.position.z = w < 640 ? 15 : 11;
    world.position.x = w >= 1024 ? 3.4 : 0;
    camera.updateProjectionMatrix();
  };
  resize();
  window.addEventListener("resize", resize);

  const mouse = { x: 0, y: 0 };
  window.addEventListener("pointermove", (e) => {
    mouse.x = (e.clientX / window.innerWidth - 0.5) * 2;
    mouse.y = (e.clientY / window.innerHeight - 0.5) * 2;
  }, { passive: true });

  let palette = [0, 1, 2, 3].map(tierColor);   // cached: no style recalculation per frame
  window.addEventListener("aii:theme", () => {
    palette = [0, 1, 2, 3].map(tierColor);
    rings.forEach((ring, t) => ring.children.forEach((c) => c.material.color.copy(tierColor(t))));
    core.material.color.copy(cssColor("primary"));
    halo.material.color.copy(cssColor("primary"));
  });

  const tmp = new THREE.Vector3();
  const step = (time) => {
    const s = time * 0.001;
    rings.forEach((ring) => (ring.rotation.z += ring.userData.speed * 0.01));
    halo.scale.setScalar(1 + Math.sin(s * 2) * 0.12);
    pulses.forEach((p, k) => {
      p.p += p.speed;
      if (p.p >= 1) Object.assign(p, { p: 0, t: pickTier(), i: Math.floor(Math.random() * 60) });
      const ring = rings[p.t];
      const target = ringPoints[p.t][p.i % ringPoints[p.t].length];
      tmp.copy(target).applyAxisAngle(new THREE.Vector3(0, 0, 1), ring.rotation.z).multiplyScalar(p.p);
      pulsePos.set([tmp.x, tmp.y, tmp.z], k * 3);
      const c = palette[p.t];
      pulseCol.set([c.r, c.g, c.b], k * 3);
    });
    pulseGeo.attributes.position.needsUpdate = true;
    pulseGeo.attributes.color.needsUpdate = true;
    world.rotation.y += (mouse.x * 0.25 - world.rotation.y) * 0.03;
    world.rotation.x += (-0.95 + mouse.y * 0.12 - world.rotation.x) * 0.03;
    renderer.render(scene, camera);
  };

  if (reducedMotion()) {
    step(0);
    return;
  }
  let visible = true;
  new IntersectionObserver(([e]) => (visible = e.isIntersecting)).observe(canvas);
  renderer.setAnimationLoop((t) => visible && !document.hidden && step(t));
}

function initScrollStory() {
  const gsap = window.gsap;
  if (!gsap || reducedMotion()) return;
  const ScrollTrigger = window.ScrollTrigger;

  const ladder = document.querySelector("[data-ladder]");
  if (ladder) {
    gsap.from("[data-ladder-line]", { scaleX: 0, transformOrigin: "left", duration: 1.2, ease: "expo.out", scrollTrigger: { trigger: ladder, start: "top 85%", once: true } });
    gsap.from(ladder.querySelectorAll("[data-ladder-step]"), {
      y: 40, opacity: 0, stagger: 0.12, duration: 0.8, ease: "expo.out", scrollTrigger: { trigger: ladder, start: "top 80%", once: true },
    });
  }

  const pipeline = document.querySelector("[data-pipeline]");
  if (pipeline) {
    gsap.fromTo("[data-pipeline-progress]", { scaleY: 0 }, {
      scaleY: 1, ease: "none", scrollTrigger: { trigger: pipeline, start: "top 70%", end: "bottom 60%", scrub: 0.6 },
    });
    pipeline.querySelectorAll("[data-pipeline-step]").forEach((stepEl) => {
      const dot = stepEl.querySelector("[data-pipeline-dot]");
      gsap.from(stepEl, { x: 24, opacity: 0, duration: 0.7, ease: "expo.out", scrollTrigger: { trigger: stepEl, start: "top 85%", once: true } });
      ScrollTrigger.create({
        trigger: stepEl, start: "top 65%",
        onEnter: () => dot.classList.add("border-primary", "bg-primary", "text-primary-ink"),
        onLeaveBack: () => dot.classList.remove("border-primary", "bg-primary", "text-primary-ink"),
      });
    });
  }
}

initHero();
initScrollStory();
