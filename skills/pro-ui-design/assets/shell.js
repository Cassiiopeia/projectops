// pro-ui-design viewer shell: mockup list, device, theme, speed switching, polling
// Settings filled by the server: device, theme, language, title
const SETTINGS = window.UI_DESIGN_SETTINGS;
const POLL_INTERVAL_MILLISECONDS = 1000;
const SPEED_CHOICES = [{ value: 1, label: "Normal speed" }, { value: 3, label: "3x slower" }];
const DEVICE_LABELS = { phone: "Phone", tablet: "Tablet", desktop: "Desktop" };
const THEME_LABELS = { light: "Light", dark: "Dark" };
const STORAGE_PREFIX = "ui-design:";
const DEVICE_META_SELECTOR = 'meta[name="ui-design-device"]';
const DESKTOP_DEVICE = "desktop";
// Page wider than the frame by more than this (rounding) is cut off
const WIDE_PAGE_TOLERANCE_PIXELS = 1;
const WIDE_PAGE_RECHECK_MILLISECONDS = 300;

const elements = {
  frame: document.getElementById("screen"), stage: document.getElementById("stage"), waiting: document.getElementById("waiting"),
  list: document.getElementById("screen-list"), status: document.getElementById("status-bar"),
  stopped: document.getElementById("stopped"), deviceNote: document.getElementById("device-note"),
  wideNotice: document.getElementById("wide-notice"), wideNoticeText: document.getElementById("wide-notice-text"),
  wideNoticeSwitch: document.getElementById("wide-notice-switch"),
  conditions: document.getElementById("condition-toggles"), pick: document.getElementById("pick"),
  recommendation: document.getElementById("recommendation"),
};
let translations = {};
let lastRevision = null;
let currentScreen = null;
let isFollowingNewest = true;
let wideNoticeTimer = null;
// Device order: the loaded mockup's own declaration > the toolbar choice (stored in the browser) > config order.
// viewerSettings.device is the device shown now; preferredDevice is the person's toolbar choice
const viewerSettings = {
  device: readStored("device", (SETTINGS.devices || ["phone"])[0]),
  theme: readStored("theme", (SETTINGS.themes || ["light"])[0]),
  speed: Number(readStored("speed", 1)),
};
let preferredDevice = viewerSettings.device;
let declaredDevice = null;
let isDeclaredDeviceOverridden = false;

function readStored(name, fallback) {
  try { return localStorage.getItem(STORAGE_PREFIX + name) ?? fallback; } catch { return fallback; }
}
function storeValue(name, value) {
  try { localStorage.setItem(STORAGE_PREFIX + name, value); } catch { /* Browsers that cannot store keep it for this tab only */ }
}
function translate(text) { return translations[text] || text; }
function translateWith(text, values) {
  return Object.entries(values).reduce((result, [name, value]) => result.replaceAll(`{${name}}`, value), translate(text));
}
function translateDevice(device) { return translate(DEVICE_LABELS[device] || device); }

// Group toggle: only one on, hidden when there is a single choice
function buildSegment(containerId, choices, selected, onSelect) {
  const container = document.getElementById(containerId);
  container.hidden = choices.length < 2;
  container.replaceChildren();
  for (const choice of choices) {
    const button = document.createElement("button");
    button.textContent = translate(choice.label);
    button.dataset.value = choice.value;
    button.className = String(choice.value) === String(selected) ? "on" : "";
    button.onclick = () => {
      container.querySelectorAll("button").forEach((item) => item.classList.remove("on"));
      button.classList.add("on");
      onSelect(choice.value);
    };
    container.append(button);
  }
}

function readFrameDocument() {
  try { return elements.frame.contentDocument; } catch { return null; }   // other origin: leave it
}
// A full-document mockup has no .ui-device frame, so html[data-device] alone changes nothing
function isFullDocumentPage(doc) {
  return Boolean(doc?.documentElement)
    && !doc.documentElement.classList.contains("ui-design-frame")
    && !doc.querySelector(".ui-device");
}
// Device the mockup says it is made for (<meta name="ui-design-device" content="desktop|tablet|phone">), or null
function readDeclaredDevice() {
  const content = readFrameDocument()?.querySelector(DEVICE_META_SELECTOR)?.getAttribute("content");
  const device = String(content || "").trim().toLowerCase();
  return Object.hasOwn(DEVICE_LABELS, device) ? device : null;
}

// A responsive page's media queries and 100vh read the iframe viewport, so give the iframe the real device width and height.
// Keep in sync with FULL_DOCUMENT_SIZES in scripts/pro_ui_design/capture_worker.py
const FRAME_SIZES = { phone: { width: "393px", height: "852px" }, tablet: { width: "820px", height: "1180px" } };
function applyDeviceToFullDocument() {
  const size = isFullDocumentPage(readFrameDocument()) ? FRAME_SIZES[viewerSettings.device] : undefined;
  elements.frame.style.width = size?.width || "";
  elements.frame.style.height = size?.height || "";
  elements.stage.classList.toggle("has-fixed-device", Boolean(size));
}

// Notice when a full-document page is wider than its Phone or Tablet frame (the right side would be cut off silently)
function updateWideNotice() {
  const doc = readFrameDocument();
  const isFixedFrame = isFullDocumentPage(doc) && Boolean(FRAME_SIZES[viewerSettings.device]);
  const pageWidth = doc?.documentElement?.scrollWidth || 0;
  const frameWidth = elements.frame.clientWidth;
  const isPageTooWide = isFixedFrame && pageWidth > frameWidth + WIDE_PAGE_TOLERANCE_PIXELS;
  elements.wideNotice.hidden = !isPageTooWide;
  if (!isPageTooWide) return;
  elements.wideNoticeText.textContent = translateWith(
    "This page is {pageWidth}px wide but {device} shows {frameWidth}px, so the right side is cut off.",
    { pageWidth, frameWidth, device: translateDevice(viewerSettings.device) });
}
// Measure now and again after images and scripts settle
function scheduleWideNoticeUpdate() {
  updateWideNotice();
  clearTimeout(wideNoticeTimer);
  wideNoticeTimer = setTimeout(updateWideNotice, WIDE_PAGE_RECHECK_MILLISECONDS);
}

// Show the declared device unless the person pressed another one for this mockup
function chooseShownDevice() {
  const isFollowingDeclaration = declaredDevice !== null && !isDeclaredDeviceOverridden;
  viewerSettings.device = isFollowingDeclaration ? declaredDevice : preferredDevice;
  document.querySelectorAll("#device-toggle button").forEach((button) => {
    button.classList.toggle("on", button.dataset.value === viewerSettings.device);
  });
  elements.deviceNote.hidden = !isFollowingDeclaration;
  elements.deviceNote.textContent = isFollowingDeclaration
    ? translateWith("Device set by this mockup: {device}", { device: translateDevice(declaredDevice) }) : "";
}
function onDevicePressed(device) {
  preferredDevice = device;
  storeValue("device", device);
  isDeclaredDeviceOverridden = true;
  chooseShownDevice();
  sendSettingsToScreen();
}
function onScreenLoaded() {
  declaredDevice = readDeclaredDevice();
  chooseShownDevice();
  sendSettingsToScreen();
}

function sendSettingsToScreen() {
  document.documentElement.classList.toggle("dark", viewerSettings.theme === "dark");
  applyDeviceToFullDocument();
  elements.frame.contentWindow?.postMessage({ type: "ui-design-settings", ...viewerSettings }, location.origin);
  scheduleWideNoticeUpdate();
}
function sendCommandToScreen(type) {
  elements.frame.contentWindow?.postMessage({ type }, location.origin);
}

function sendControl(name, value) {
  elements.frame.contentWindow?.postMessage({ type: "ui-design-control", name, value }, location.origin);
}
// Option and language switches, condition toggles and the recommendation of the shown mockup (empty when it declares none)
function renderControls(controls, state) {
  const toChoices = (list) => (list || []).map(({ id, label }) => ({ value: id, label }));
  buildSegment("option-toggle", toChoices(controls?.options), state?.option, (value) => sendControl("option", value));
  buildSegment("language-toggle", toChoices(controls?.languages), state?.language, (value) => sendControl("language", value));
  elements.conditions.replaceChildren(...(controls?.conditions || []).map(({ id, label }) => {
    const button = document.createElement("button");
    button.className = "action condition" + (state.on.includes(id) ? " on" : "");
    button.setAttribute("aria-pressed", String(state.on.includes(id)));
    button.textContent = label;
    button.onclick = () => sendControl("condition", id);
    return button;
  }));
  const recommended = controls?.options.find((item) => item.id === controls.recommended);
  elements.pick.hidden = !controls?.options.length;
  elements.recommendation.hidden = !recommended;
  elements.recommendation.textContent = recommended
    ? `${translate("Recommended")}: ${recommended.label}${controls.reason ? ` · ${controls.reason}` : ""}` : "";
}

function buildToolbar() {
  const devices = (SETTINGS.devices || []).map((value) => ({ value, label: DEVICE_LABELS[value] || value }));
  const themes = (SETTINGS.themes || []).map((value) => ({ value, label: THEME_LABELS[value] || value }));
  const update = (name) => (value) => { viewerSettings[name] = value; storeValue(name, value); sendSettingsToScreen(); };
  buildSegment("device-toggle", devices, viewerSettings.device, onDevicePressed);
  buildSegment("theme-toggle", themes, viewerSettings.theme, update("theme"));
  buildSegment("speed-toggle", SPEED_CHOICES, viewerSettings.speed, update("speed"));
  document.getElementById("play-all").onclick = () => sendCommandToScreen("ui-design-play-all");
  document.getElementById("reset").onclick = () => sendCommandToScreen("ui-design-reset");
  elements.pick.onclick = () => sendCommandToScreen("ui-design-pick");
  elements.wideNoticeSwitch.onclick = () => onDevicePressed(DESKTOP_DEVICE);
}

function showScreen(name, force) {
  if (name === currentScreen && !force) return;
  if (name !== currentScreen) isDeclaredDeviceOverridden = false;
  currentScreen = name;
  renderControls(null);
  elements.frame.src = `/screens/${encodeURIComponent(name)}`;
  elements.frame.hidden = false;
  elements.waiting.hidden = true;
  elements.status.classList.remove("picked");
  elements.status.textContent = translate("Look, press around, then reply in the terminal.");
}

function renderList(screens, newest) {
  elements.list.replaceChildren();
  screens.forEach((screen) => {
    const button = document.createElement("button");
    button.className = "screen-link" + (screen.name === currentScreen ? " on" : "");
    button.textContent = screen.name.replace(/\.html$/i, "");
    const note = document.createElement("small");
    note.textContent = screen.name === newest ? translate("Newest") : new Date(screen.modified_ms).toLocaleTimeString();
    button.append(note);
    button.onclick = () => {
      isFollowingNewest = screen.name === newest;
      showScreen(screen.name);
      renderList(screens, newest);
    };
    elements.list.append(button);
  });
}

// Polling: follow a new mockup, keep a pinned older one in place
async function pollState() {
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    if (!response.ok) throw new Error(String(response.status));
    const state = await response.json();
    elements.stopped.classList.remove("on");
    if (state.revision !== lastRevision) {
      const isFirstLoad = lastRevision === null;
      lastRevision = state.revision;
      if (state.current && (isFollowingNewest || isFirstLoad)) {
        showScreen(state.current, true);
      }
      renderList(state.screens, state.current);
    }
  } catch {
    elements.stopped.classList.add("on");
  }
}

elements.frame.addEventListener("load", onScreenLoaded);
window.addEventListener("message", (event) => {
  if (event.origin !== location.origin || event.source !== elements.frame.contentWindow) return;
  if (event.data?.type === "ui-design-controls") renderControls(event.data.controls, event.data.state);
  if (event.data?.type === "ui-design-choice") {
    elements.status.classList.add("picked");
    elements.status.textContent = `${translate("Selected")}: ${event.data.text}. ${translate("Reply in the terminal to continue.")}`;
  }
});

async function loadTranslations() {
  if (!String(SETTINGS.language || "").toLowerCase().startsWith("ko")) return;
  try {
    translations = await (await fetch("/assets/viewer-i18n.ko.json")).json();
  } catch { /* Show English if the dictionary cannot be read */ }
}

async function main() {
  await loadTranslations();
  document.getElementById("session-title").textContent = SETTINGS.title || "";
  document.title = SETTINGS.title || "Mockups";
  document.querySelectorAll("[data-i18n]").forEach((element) => {
    element.textContent = translate(element.dataset.i18n);
  });
  buildToolbar();
  document.documentElement.classList.toggle("dark", viewerSettings.theme === "dark");
  await pollState();
  setInterval(pollState, POLL_INTERVAL_MILLISECONDS);
}
main();
