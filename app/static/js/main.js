// Global bootstrap: motion, navigation, forms, shared components, flash messages.
import { initMotion } from "./animations.js";
import { initNavigation } from "./navigation.js";
import { initForms } from "./forms.js";
import { initModals } from "./components/modal.js";
import { initTabs, initSpotlight, initMagnetic, initDropdowns, initCopyButtons } from "./components/interactions.js";
import { toast } from "./components/toast.js";
import { readJson } from "./components/format.js";

initNavigation();
initForms();
initModals();
initTabs();
initSpotlight();
initMagnetic();
initDropdowns();
initCopyButtons();
initMotion();

(readJson("flash-data") || []).forEach(([category, message]) => toast(message, category));
