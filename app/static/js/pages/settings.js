import { del, patch, put } from "../api.js";
import { confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { clearErrors, setBusy, setFieldError, validateForm } from "../forms.js";

function bindJsonForm(form, send, { reset = false, success } = {}) {
  if (!form) return;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearErrors(form);
    if (!validateForm(form)) return;
    const btn = form.querySelector('[type="submit"]');
    setBusy(btn, true);
    try {
      await send(Object.fromEntries(new FormData(form)));
      toast(success, "success");
      if (reset) form.reset();
    } catch (err) {
      if (err.field) setFieldError(form, err.field, err.message);
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });
}

bindJsonForm(document.getElementById("profile-form"), (d) => patch("/api/profile", d), { success: "Profile saved" });
bindJsonForm(document.getElementById("password-form"), (d) => put("/api/profile/password", d), { reset: true, success: "Password updated" });

const delForm = document.getElementById("delete-account-form");
delForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearErrors(delForm);
  if (!delForm.password.value) return setFieldError(delForm, "password", "Enter your password to confirm.");
  if (!(await confirmDialog({ title: "Delete your account?", text: "All your tasks, datasets and experiments are permanently removed.", confirmLabel: "Delete account" }))) return;
  try {
    await del("/api/profile", { password: delForm.password.value });
    location.href = "/";
  } catch (err) {
    if (err.field) setFieldError(delForm, err.field, err.message);
    toast(err.message, "error");
  }
});

// Router / evaluator policy (admin)
const settingsForm = document.getElementById("settings-form");
settingsForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearErrors(settingsForm);
  const body = {};
  let invalid = false;
  settingsForm.querySelectorAll("[data-type]").forEach((input) => {
    const type = input.dataset.type;
    if (type === "bool") body[input.name] = input.checked;
    else if (type === "list") body[input.name] = input.value.split(",").map((s) => s.trim()).filter(Boolean);
    else {
      const v = Number(input.value);
      const min = input.min !== "" ? Number(input.min) : -Infinity;
      const max = input.max !== "" ? Number(input.max) : Infinity;
      if (input.value === "" || Number.isNaN(v) || v < min || v > max || (type === "int" && !Number.isInteger(v))) {
        setFieldError(settingsForm, input.name, `Enter a ${type === "int" ? "whole number" : "number"} between ${input.min} and ${input.max}.`);
        invalid = true;
      } else body[input.name] = v;
    }
  });
  if (invalid) return toast("Fix the highlighted values.", "error");
  const btn = settingsForm.querySelector('[type="submit"]');
  setBusy(btn, true);
  try {
    await put("/api/settings", body);
    toast("Policy saved - new tasks use these values", "success");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    setBusy(btn, false);
  }
});

// Users (admin)
document.querySelectorAll("[data-user-role]").forEach((sel) =>
  sel.addEventListener("change", async () => {
    try {
      await patch(`/api/users/${sel.dataset.userRole}`, { role: sel.value });
      toast("Role updated", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  })
);
document.querySelectorAll("[data-user-active]").forEach((cb) =>
  cb.addEventListener("change", async () => {
    try {
      await patch(`/api/users/${cb.dataset.userActive}`, { active: cb.checked });
      toast(cb.checked ? "User activated" : "User deactivated", "success");
    } catch (err) {
      cb.checked = !cb.checked;
      toast(err.message, "error");
    }
  })
);
document.querySelectorAll("[data-user-delete]").forEach((btn) =>
  btn.addEventListener("click", async () => {
    if (!(await confirmDialog({ title: `Delete ${btn.dataset.name}?`, text: "Their tasks, datasets and experiments are deleted too.", confirmLabel: "Delete user" }))) return;
    try {
      await del(`/api/users/${btn.dataset.userDelete}`);
      document.querySelector(`[data-user-row="${btn.dataset.userDelete}"]`)?.remove();
      toast("User deleted", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  })
);
