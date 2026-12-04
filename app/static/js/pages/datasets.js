// Datasets list + detail: upload (XHR for progress), search, edit, delete.
import { del, patch } from "../api.js";
import { closeModal, confirmDialog } from "../components/modal.js";
import { toast } from "../components/toast.js";
import { clearErrors, setBusy, setFieldError } from "../forms.js";

const MAX_BYTES = 10 * 1024 * 1024;

// Search auto-submit
document.querySelectorAll("[data-autosubmit]").forEach((input) => {
  let t;
  input.addEventListener("input", () => (clearTimeout(t), (t = setTimeout(() => input.form.requestSubmit(), 400))));
});

// ---------------------------------------------------------------- upload
const uploadForm = document.getElementById("upload-form");
if (uploadForm) {
  const fileInput = uploadForm.querySelector("#ds-file");
  const zone = uploadForm.querySelector("[data-dropzone]");
  const label = uploadForm.querySelector("[data-file-label]");
  const progress = uploadForm.querySelector("[data-progress]");
  fileInput.addEventListener("change", () => {
    const f = fileInput.files[0];
    label.textContent = f ? `${f.name} · ${(f.size / 1024).toFixed(0)} KB` : "Drop a file here or click to browse";
    setFieldError(uploadForm, "file", null);
    if (f && !uploadForm.elements.namedItem("name").value) uploadForm.elements.namedItem("name").value = f.name.replace(/\.[^.]+$/, "");
  });
  ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => (e.preventDefault(), zone.classList.add("border-primary"))));
  ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => (e.preventDefault(), zone.classList.remove("border-primary"))));
  zone.addEventListener("drop", (e) => {
    if (e.dataTransfer.files.length) {
      fileInput.files = e.dataTransfer.files;
      fileInput.dispatchEvent(new Event("change"));
    }
  });

  uploadForm.addEventListener("submit", (e) => {
    e.preventDefault();
    clearErrors(uploadForm);
    const f = fileInput.files[0];
    if (!f) return setFieldError(uploadForm, "file", "Choose a CSV or TSV file to upload.");
    if (!/\.(csv|tsv)$/i.test(f.name)) return setFieldError(uploadForm, "file", "Only .csv and .tsv files are supported.");
    if (f.size > MAX_BYTES) return setFieldError(uploadForm, "file", "The file exceeds the 10 MB limit.");
    if (f.size === 0) return setFieldError(uploadForm, "file", "The file is empty.");
    const btn = uploadForm.querySelector("#upload-btn");
    setBusy(btn, true);
    progress.classList.remove("hidden");
    const bar = progress.firstElementChild;
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/datasets");
    xhr.setRequestHeader("X-CSRFToken", document.querySelector('meta[name="csrf-token"]').content);
    xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.addEventListener("progress", (ev) => ev.lengthComputable && (bar.style.transform = `scaleX(${ev.loaded / ev.total})`));
    xhr.onload = () => {
      setBusy(btn, false);
      let data = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status === 201 && data?.ok) {
        toast(`Uploaded ${data.data.name} (${data.data.n_rows.toLocaleString()} rows)`, "success");
        location.href = `/datasets/${data.data.id}`;
        return;
      }
      progress.classList.add("hidden");
      const msg = data?.error || (xhr.status === 413 ? "The file exceeds the maximum upload size." : `Upload failed (${xhr.status}).`);
      setFieldError(uploadForm, data?.field || "file", msg);
      toast(msg, "error");
    };
    xhr.onerror = () => {
      setBusy(btn, false);
      progress.classList.add("hidden");
      toast("Network error during upload.", "error");
    };
    const fd = new FormData(uploadForm);
    xhr.send(fd);
  });
}

// ---------------------------------------------------------------- delete
document.querySelectorAll("[data-delete-dataset]").forEach((btn) =>
  btn.addEventListener("click", async () => {
    const ok = await confirmDialog({
      title: `Delete "${btn.dataset.name}"?`,
      text: "The file is removed from storage. Tasks that used it keep their results but lose the dataset link.",
      confirmLabel: "Delete dataset",
    });
    if (!ok) return;
    try {
      await del(`/api/datasets/${btn.dataset.deleteDataset}`);
      toast("Dataset deleted", "success");
      if (btn.dataset.redirect) return (location.href = btn.dataset.redirect);
      const card = document.querySelector(`[data-dataset-card="${btn.dataset.deleteDataset}"]`);
      if (window.gsap) window.gsap.to(card, { opacity: 0, scale: 0.96, duration: 0.25, onComplete: () => card.remove() });
      else card.remove();
    } catch (err) {
      toast(err.message, "error");
    }
  })
);

// ---------------------------------------------------------------- edit
const editForm = document.getElementById("edit-form");
editForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearErrors(editForm);
  const name = editForm.elements.namedItem("name").value.trim();
  if (!name) return setFieldError(editForm, "name", "Name is required.");
  const btn = editForm.querySelector('[type="submit"]');
  setBusy(btn, true);
  try {
    const res = await patch(`/api/datasets/${editForm.dataset.id}`, { name, description: editForm.description.value });
    document.querySelector("[data-ds-name]").textContent = res.data.name;
    const desc = document.querySelector("[data-ds-desc]");
    if (desc) desc.textContent = res.data.description;
    closeModal(document.getElementById("edit-modal"));
    toast("Dataset updated", "success");
  } catch (err) {
    if (err.field) setFieldError(editForm, err.field, err.message);
    toast(err.message, "error");
  } finally {
    setBusy(btn, false);
  }
});
