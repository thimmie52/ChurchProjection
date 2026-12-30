const $ = (id) => document.getElementById(id);
let state = null;
let previewedQuery = null; // the search text whose verse is in preview; Enter again shows it

// --- server ---------------------------------------------------------------

const send = connect("/ws/operator", (message) => {
  if (message.type === "state") { state = message; render(); }
  if (message.type === "transcript") addTranscript(message);
  if (message.type === "error") notify(message.message);
}, (up) => {
  if (up) notify("");
  else notify("Lost connection to the server. The projector keeps its last verse. Reconnecting…", true);
});

function act(action, extra = {}) {
  if (!send({ action, ...extra })) notify("Not connected, so that did not go through. Reconnecting…", true);
}

let noticeTimer;
function notify(text, stay = false) {
  clearTimeout(noticeTimer);
  $("notice").textContent = text;
  $("notice").hidden = !text;
  if (text && !stay) noticeTimer = setTimeout(() => notify(""), 6000);
}

// --- drawing --------------------------------------------------------------

function button(label, onClick, title) {
  const el = document.createElement("button");
  el.textContent = label;
  if (title) { el.title = title; el.setAttribute("aria-label", title); }
  el.onclick = onClick;
  return el;
}

function drawList(list, items, emptyText, extraButton) {
  const key = JSON.stringify([items, state?.live?.reference]);
  if (list.dataset.key === key) return; // leave it alone, so scroll and focus survive
  list.dataset.key = key;
  if (!items.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = emptyText;
    list.replaceChildren(...(emptyText ? [li] : []));
    return;
  }
  list.replaceChildren(...items.map((item) => {
    const { reference, text } = item;
    const li = document.createElement("li");
    li.classList.toggle("is-live", state?.live?.reference === reference);
    const pick = button("", () => act("preview", { reference }), `Preview ${reference}`);
    pick.className = "pick";
    const name = document.createElement("strong");
    name.textContent = reference;
    const line = document.createElement("span");
    line.textContent = text.length > 90 ? `${text.slice(0, 90)}…` : text;
    if (item.quoted) {
      const tag = document.createElement("em");
      tag.textContent = "Quoted";
      tag.title = "Matched from the words, no reference was spoken";
      line.prepend(tag, " ");
    }
    pick.append(name, line);
    li.append(pick, button("Show", () => act("show", { reference }), `Show ${reference} now`), extraButton(reference));
    return li;
  }));
}

const queueButton = (reference) => button("Queue", () => act("queue", { reference }), `Add ${reference} to queue`);
const removeButton = (reference) => button("Remove", () => act("unqueue", { reference }), `Remove ${reference} from queue`);

function drawMonitor(name, passage) {
  const slide = passage && { ...passage.slides[passage.index], translation: passage.translation };
  drawSlide($(name), slide, state.look);
  $(name).parentElement.classList.toggle("on", Boolean(passage));
  const place = passage && passage.slides.length > 1 ? `, slide ${passage.index + 1} of ${passage.slides.length}` : "";
  $(`${name}-ref`).textContent = passage ? passage.reference + place : "Nothing";
}

function render() {
  const { preview, live, look } = state;
  drawMonitor("preview", preview);
  drawMonitor("live", live);
  $("show").disabled = $("queue-preview").disabled = !preview;
  $("clear").disabled = !live;
  document.querySelectorAll('[data-action="next"], [data-action="previous"]').forEach((b) => { b.disabled = !live && !preview; });

  const slides = preview && preview.slides.length > 1 ? preview.slides : [];
  $("slides").replaceChildren(...slides.map((slide, index) => {
    const same = slides.filter((s) => s.label === slide.label); // the parts of a split verse: 9a, 9b, 9c
    const part = same.length > 1 ? "abcdefgh"[same.indexOf(slide)] : "";
    const b = button(slide.label.split(":").pop() + part, () => act("slide", { index }), `Preview ${slide.label}${part}`);
    b.setAttribute("aria-current", String(index === preview.index));
    return b;
  }));

  drawList($("detections"), state.detections, "Verses heard in the sermon appear here.", queueButton);
  drawList($("queue"), state.queue, "Line up verses before the service.", removeButton);
  drawList($("results"), searchResults, searchNote, queueButton);

  document.querySelector(`[name="mode"][value="${state.mode}"]`).checked = true;
  $("displays").textContent = state.displays === 1 ? "1 projector connected" : `${state.displays || "No"} projectors connected`;
  $("displays").classList.toggle("none", !state.displays);
  if (document.activeElement !== $("size")) $("size").value = look.size;
  $("theme").value = look.theme;
  document.querySelector(`[name="position"][value="${look.position}"]`).checked = true;
  $("numbers").checked = look.numbers;
  drawImages();
  renderMic();
}

function drawImages() {
  const { images, look } = state;
  $("image-options").hidden = !look.image;
  if (document.activeElement !== $("dim")) $("dim").value = look.dim;
  const list = $("images");
  const key = JSON.stringify([images, look.image]);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  const focused = [...list.children].indexOf(document.activeElement);
  list.replaceChildren(...["", ...images].map((image, i) => {
    const b = button(image ? "" : "None", () => act("look", { value: { image } }), image ? `Background image ${i}` : "No image");
    if (image) b.style.backgroundImage = `url("/backgrounds/${image}")`;
    b.setAttribute("aria-pressed", String(image === look.image));
    return b;
  }));
  list.children[focused]?.focus();
}

function addTranscript({ text, is_final }) {
  $("interim").textContent = is_final ? "" : text;
  if (!is_final) return;
  const lines = $("lines");
  const atEnd = lines.scrollHeight - lines.scrollTop - lines.clientHeight < 40;
  const p = document.createElement("p");
  p.textContent = text;
  lines.append(p);
  while (lines.children.length > 200) lines.firstChild.remove();
  if (atEnd) lines.scrollTop = lines.scrollHeight;
}

// --- search ---------------------------------------------------------------

let searchResults = [];
let searchNote = "";
let searchNumber = 0;

$("query").oninput = () => { previewedQuery = null; };
$("search").onsubmit = async (event) => {
  event.preventDefault();
  const query = $("query").value.trim();
  if (!query) return;
  if (query === previewedQuery) {
    previewedQuery = null;
    act("show");
    return;
  }
  const number = ++searchNumber;
  let found;
  try {
    const response = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
    if (!response.ok) throw new Error(response.status);
    found = await response.json();
  } catch {
    notify("Search failed. Check that the server is running.");
    return;
  }
  if (number !== searchNumber) return; // a newer search has started
  if (found.kind === "reference") {
    searchResults = [];
    searchNote = "";
    act("preview", { reference: found.results[0].reference });
    if ($("query").value.trim() === query) previewedQuery = query;
  } else {
    searchResults = found.results;
    searchNote = `Nothing found for “${query}”.`;
  }
  if (state) drawList($("results"), searchResults, searchNote, queueButton);
};

// --- microphone -----------------------------------------------------------

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let chromeOn = false;
let micError = "";
const sendTranscript = connect("/ws/transcript", () => {});

function startChrome() {
  if (!Recognition) { notify("This browser has no speech recognition. Use Chrome or Edge, or switch to Whisper."); return; }
  micError = "";
  chromeOn = true;
  const session = new Recognition();
  recognition = session;
  session.lang = "en-NG";
  session.continuous = true;
  session.interimResults = true;
  session.onresult = (event) => {
    micError = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const text = event.results[i][0].transcript.trim();
      if (text) sendTranscript({ text, is_final: event.results[i].isFinal, source: "chrome" });
    }
    renderMic();
  };
  session.onerror = ({ error }) => {
    if (error === "no-speech" || error === "aborted") return;
    if (error === "not-allowed" || error === "service-not-allowed" || error === "audio-capture") {
      chromeOn = false;
      micError = error === "audio-capture" ? "No microphone found" : "Microphone blocked. Allow it in the address bar";
    } else {
      micError = error === "network" ? "No internet for speech recognition, retrying" : `Speech error: ${error}`;
    }
    renderMic();
  };
  session.onend = () => { // Chrome stops by itself every so often
    if (recognition === session && chromeOn) {
      setTimeout(() => { if (recognition === session && chromeOn) try { session.start(); } catch {} }, micError ? 2000 : 250);
    }
  };
  session.start();
}

function stopChrome() {
  chromeOn = false;
  micError = "";
  recognition?.stop();
  $("interim").textContent = "";
}

function renderMic() {
  const whisper = state?.whisper || { state: "off", error: "" };
  const on = chromeOn || whisper.state === "on";
  const loading = whisper.state === "loading";
  if (whisper.state !== "off") $("source").value = "whisper";
  $("source").disabled = on || loading;
  $("listen").disabled = loading;
  $("listen").textContent = on ? "Stop listening" : "Start listening";
  $("listen").setAttribute("aria-pressed", String(on));
  $("mic-status").textContent = micError || (loading ? "Loading Whisper…" : on ? "Listening" : whisper.error);
}

$("listen").onclick = () => {
  if (chromeOn) stopChrome();
  else if (state?.whisper.state === "on") act("whisper", { value: false });
  else if ($("source").value === "whisper") act("whisper", { value: true });
  else startChrome();
  renderMic();
};

// --- controls -------------------------------------------------------------

document.querySelectorAll("[data-action]").forEach((b) => { b.onclick = () => act(b.dataset.action); });
$("queue-preview").onclick = () => state?.preview && act("queue", { reference: state.preview.reference });
document.querySelectorAll('[name="mode"]').forEach((r) => { r.onchange = () => act("mode", { value: r.value }); });
document.querySelectorAll('[name="position"]').forEach((r) => { r.onchange = () => act("look", { value: { position: r.value } }); });
$("theme").onchange = (e) => act("look", { value: { theme: e.target.value } });
$("size").oninput = (e) => act("look", { value: { size: Number(e.target.value) } });
$("dim").oninput = (e) => act("look", { value: { dim: Number(e.target.value) } });
$("add-image").onclick = () => $("image-file").click();
$("image-file").onchange = async (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  $("add-image").disabled = true;
  const problems = [];
  for (const file of files) {
    try {
      const response = await fetch("/api/backgrounds", { method: "POST", body: file });
      if (!response.ok) problems.push(`${file.name} ${(await response.json()).detail}.`);
    } catch {
      problems.push(`${file.name} could not be uploaded. Check that the server is running and the file is under 20 MB.`);
    }
  }
  $("add-image").disabled = false;
  if (problems.length) notify(problems.join(" "));
};
$("delete-image").onclick = async () => {
  const image = state?.look.image;
  if (!image || !confirm("Delete this image from the app?")) return;
  const response = await fetch(`/api/backgrounds/${image}`, { method: "DELETE" }).catch(() => null);
  if (!response?.ok) notify("The image could not be deleted.");
};
$("numbers").onchange = (e) => act("look", { value: { numbers: e.target.checked } });
$("open-display").onclick = () => {
  window.open("/display", "projector", "popup,width=960,height=540");
  notify("Drag the new window to the projector screen, then press F for full screen.");
};

// After a mouse click on a setting, give the arrow keys back to Next and Previous.
addEventListener("change", (event) => {
  if (event.target.matches("select, [type=radio], [type=checkbox], [type=range]") && !event.target.matches(":focus-visible")) {
    event.target.blur();
  }
});

addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const target = event.target;
  if (target.matches("input, select, textarea")) {
    if (event.key === "Escape") target.blur(); // a second Esc clears the projector
    return;
  }
  const keys = {
    ArrowRight: "next", PageDown: "next", ArrowLeft: "previous", PageUp: "previous", Escape: "clear", Enter: "show",
  };
  if (event.key === "/") {
    event.preventDefault();
    $("query").focus();
    $("query").select();
  } else if (keys[event.key]) {
    if (event.key === "Enter" && target.matches("button")) return; // Enter presses the focused button
    event.preventDefault();
    if (event.repeat) return;
    if (event.key === "Enter" && !state?.preview) return;
    act(keys[event.key]);
  }
});
