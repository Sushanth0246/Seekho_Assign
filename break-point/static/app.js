"use strict";
const $ = (id) => document.getElementById(id);
let images = [];
let session = null;
let state = null;
let busy = false;

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text; // textContent only: no HTML injection
  if (cls) node.className = cls;
  return node;
}

function show(id) {
  for (const s of ["upload", "confirm", "tutor"]) $(s).hidden = s !== id;
  $("restart").hidden = id === "upload";
  $("error").hidden = true;
}

async function api(path, body) {
  if (busy) return null;
  busy = true;
  $("busy").hidden = false;
  $("error").hidden = true;
  try {
    const options = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    const response = await fetch(path, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Something went wrong.");
    return data;
  } catch (error) {
    $("error").textContent = error.message;
    $("error").hidden = false;
    return null;
  } finally {
    busy = false;
    $("busy").hidden = true;
  }
}

// Shrink photos in the browser so uploads stay small.
async function shrink(file) {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const url = canvas.toDataURL("image/jpeg", 0.88);
  return { mime: "image/jpeg", data: url.split(",")[1], url };
}

$("photos").addEventListener("change", async (event) => {
  images = [];
  $("previews").replaceChildren();
  try {
    for (const file of [...event.target.files].slice(0, 2)) {
      const image = await shrink(file);
      images.push({ mime: image.mime, data: image.data });
      const img = el("img");
      img.src = image.url;
      img.alt = "Your photo";
      $("previews").append(img);
    }
  } catch {
    images = [];
    $("error").textContent = "That file could not be opened. Use a JPG or PNG photo.";
    $("error").hidden = false;
  }
  $("read").disabled = !images.length;
});

$("read").onclick = async () => {
  const data = await api("/api/read", { images });
  if (!data) return;
  $("question").value = data.question;
  $("lines").value = data.lines.join("\n");
  show("confirm");
};

$("manual").onclick = () => show("confirm");
$("restart").onclick = () => location.reload();

$("start").onclick = () => begin({
  question: $("question").value,
  lines: $("lines").value.split("\n"),
  language: $("language").value,
});

async function begin(body) {
  const data = await api("/api/start", body);
  if (!data) return;
  session = data.session;
  state = data.state;
  show("tutor");
  render();
}

async function act(type, value) {
  const data = await api("/api/act", { session, type, value });
  if (!data) return false;
  state = data.state;
  render();
  return true;
}

function render() {
  $("q").textContent = state.question;
  $("work").replaceChildren(...state.lines.map((line, i) => {
    const item = el("li", undefined, line.status);
    if (state.phase === "spot") {
      const button = el("button", line.text);
      button.type = "button";
      button.onclick = () => act("spot", i);
      item.append(button);
    } else {
      item.append(el("span", line.text));
    }
    return item;
  }));
  $("accepted").replaceChildren(...state.accepted.map((t) => el("li", t)));
  $("mode").textContent = state.verified
    ? "Lines are checked by calculation, not by AI opinion."
    : "I couldn't verify this one by calculation, so the AI is judging. Double-check with your teacher.";

  $("chat").replaceChildren(...state.log.map((m) => el("div", m.text, "msg " + m.from)));
  $("chat").scrollTop = $("chat").scrollHeight;

  $("options").replaceChildren(...(state.options || []).map((text, i) => {
    const button = el("button", text, "quiet");
    button.onclick = () => act("choice", i);
    return button;
  }));

  $("note").hidden = !state.handoff;
  $("notetext").textContent = state.handoff || "";

  const typing = ["test", "fix"].includes(state.phase) || (state.phase === "done" && !state.explained);
  $("answer").hidden = state.phase === "done" && state.explained;
  $("text").parentElement.hidden = !typing;
  $("keys").hidden = !["test", "fix"].includes(state.phase);
  $("stuck").hidden = state.phase === "done";
  $("text").placeholder = { test: "The number you get", fix: "Type your corrected line", done: "In my own words…" }[state.phase] || "";
  $("send").textContent = state.phase === "done" ? "Save" : "Check";
}

$("answer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const value = $("text").value.trim();
  if (!value) return;
  const type = { test: "test", fix: "fix", done: "explain" }[state.phase];
  if (type && await act(type, value)) $("text").value = "";
});

$("stuck").onclick = () => act("stuck", null);
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(state.handoff);
    $("copy").textContent = "Copied";
  } catch {
    $("copy").textContent = "Select the text and copy it";
  }
};

for (const [label, insert] of [["x", "x"], ["=", "="], ["+", "+"], ["−", "-"], ["x²", "^2"], ["√", "sqrt("], ["(", "("], [")", ")"], ["/", "/"], ["or", " or "]]) {
  const key = el("button", label);
  key.type = "button";
  key.onclick = () => {
    const box = $("text");
    box.setRangeText(insert, box.selectionStart, box.selectionEnd, "end");
    box.focus();
  };
  $("keys").append(key);
}

(async () => {
  const config = await api("/api/config");
  if (!config) return;
  $("nokey").hidden = config.hasKey;
  $("language").replaceChildren(...config.languages.map((l) => el("option", l)));
})();
