// Client-side validation mirroring the server rules, field error display and busy states.
const RULES = {
  required: (v) => (v.trim() ? null : "This field is required."),
  email: (v) => (!v || /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim()) ? null : "Enter a valid email address."),
  password: (v) => {
    if (v.length < 8) return "Password must be at least 8 characters.";
    if (!/[A-Za-z]/.test(v) || !/\d/.test(v)) return "Password must contain at least one letter and one number.";
    return null;
  },
  name: (v) => (/^[\p{L}\p{N} .'\-_]{2,120}$/u.test(v.trim()) ? null : "Enter your name (2-120 letters)."),
};

const fieldOf = (input) => input.closest(".field");

export function setFieldError(form, name, message) {
  const input = form.querySelector(`[name="${name}"]`);
  const field = input && fieldOf(input);
  const slot = form.querySelector(`[data-error-for="${name}"]`);
  if (field) {
    field.classList.toggle("is-invalid", Boolean(message));
    field.classList.remove("is-valid");
  }
  if (input) input.setAttribute("aria-invalid", message ? "true" : "false");
  if (slot) slot.textContent = message || "";
  if (message && input && window.gsap && field) {
    window.gsap.fromTo(field, { x: 0 }, { x: 0, keyframes: { x: [-5, 5, -3, 3, 0] }, duration: 0.35, ease: "power1.out" });
  }
}

export function clearErrors(form) {
  form.querySelectorAll(".field.is-invalid").forEach((f) => f.classList.remove("is-invalid"));
  form.querySelectorAll("[data-error-for]").forEach((s) => (s.textContent = ""));
  form.querySelectorAll("[aria-invalid]").forEach((i) => i.setAttribute("aria-invalid", "false"));
}

function validateInput(input, form) {
  const rules = (input.dataset.validate || "").split(/\s+/).filter(Boolean);
  const value = input.type === "file" ? (input.files.length ? "x" : "") : input.value;
  for (const rule of rules) {
    let msg = null;
    if (rule.startsWith("match:")) {
      const other = form.querySelector(`[name="${rule.slice(6)}"]`);
      msg = other && other.value !== value ? "Passwords do not match." : null;
    } else if (rule.startsWith("min:")) {
      msg = value.trim().length < parseInt(rule.slice(4), 10) ? `Enter at least ${rule.slice(4)} characters.` : null;
    } else if (RULES[rule]) {
      if (rule !== "required" && !value) continue;
      msg = RULES[rule](value);
    }
    if (msg) return msg;
  }
  return null;
}

export function validateForm(form) {
  let first = null;
  form.querySelectorAll("[data-validate]").forEach((input) => {
    const msg = validateInput(input, form);
    setFieldError(form, input.name, msg);
    if (!msg && input.value) fieldOf(input)?.classList.add("is-valid");
    if (msg && !first) first = input;
  });
  first?.focus();
  return !first;
}

export function setBusy(button, busy) {
  if (!button) return;
  button.setAttribute("aria-busy", busy ? "true" : "false");
  button.disabled = busy;
}

/** Progressive enhancement for plain HTML forms marked data-validate-form. */
export function initForms() {
  document.querySelectorAll("form[data-validate-form]").forEach((form) => {
    form.setAttribute("novalidate", "");
    form.querySelectorAll("[data-validate]").forEach((input) =>
      input.addEventListener("blur", () => {
        if (!input.value) return;
        setFieldError(form, input.name, validateInput(input, form));
      })
    );
    form.addEventListener("submit", (e) => {
      if (!validateForm(form)) {
        e.preventDefault();
        return;
      }
      setBusy(form.querySelector('[type="submit"]'), true);
    });
  });
  // Password visibility toggles
  document.querySelectorAll("[data-toggle-password]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.togglePassword);
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", String(show));
      btn.textContent = show ? "Hide" : "Show";
    })
  );
}
