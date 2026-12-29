"use strict";

const $ = (id) => document.getElementById(id);
const STATES = {
  empty: "Add a video", ready: "Ready", running: "Working", review: "Check the hooks",
  failed: "Stopped by an error", cancelled: "Stopped", done: "Finished",
};
const STEPS = {
  script: [["transcribe", "Listen to the video"], ["plan", "Plan the parts"], ["review", "Polish the text"]],
  video: [["voices", "Record the voices"], ["srt", "Make the subtitles"], ["render", "Make the videos"]],
};

let current = null;     // the open project, as last sent by the server
let drawnHooks = null;  // so a refresh does not overwrite what is being typed
let drawnParts = null;  // so a refresh does not restart a playing video
let uploading = null;
let timer = null;

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function say(text) {
  $("message").textContent = text || "";
  $("message").hidden = !text;
  if (text) window.scrollTo(0, 0);
}

function errorText(data) {
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) return data.detail.map((d) => d.msg).join(". ");
  return "Something went wrong on the PC";
}

async function api(method, path, body) {
  let response;
  try {
    response = await fetch("/api" + path, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Cannot reach the PC. Is the app still running there?");
  }
  const data = await response.json().catch(() => null);
  if (response.status === 401 && path !== "/login") {
    show("login");
    throw new Error("");
  }
  if (!response.ok) throw new Error(errorText(data));
  return data;
}

// Runs an action from a button: blocks double taps and shows errors
async function act(button, action) {
  say("");
  if (button) button.disabled = true;
  try {
    await action();
  } catch (error) {
    say(error.message);
  } finally {
    if (button) button.disabled = false;
  }
}

function show(view) {
  clearTimeout(timer);
  for (const id of ["login", "home", "project"]) $(id).hidden = id !== view;
  $("back").hidden = view !== "project";
  if (view !== "project") {
    $("heading").textContent = "Recap Studio";
    $("part-list").replaceChildren(); // stops a playing video
    current = drawnHooks = drawnParts = null;
  }
}

// --- list of projects

async function openHome() {
  const projects = await api("GET", "/projects");
  show("home");
  $("no-projects").hidden = projects.length > 0;
  $("projects").replaceChildren(...projects.map((p) => {
    const button = element("button", { className: "item", type: "button" },
      element("span", { textContent: p.name }), element("span", { textContent: STATES[p.state] }));
    button.onclick = () => { location.hash = p.id; };
    return element("li", {}, button);
  }));
}

// --- one project

async function openProject(id) {
  const project = await api("GET", "/projects/" + id);
  show("project");
  draw(project, true);
  if (project.state === "empty") await drawInbox();
}

function draw(project, first = false) {
  const before = current;
  current = project;
  const { state, phase } = project;
  const running = state === "running";
  const hasVideo = state !== "empty";
  const hasScripts = project.episodes.length > 0;
  const stopped = state === "failed" || state === "cancelled";

  $("heading").textContent = project.name;
  $("status").textContent = STATES[state];
  $("add-video").hidden = hasVideo;
  $("cancel").hidden = !running;
  $("delete").hidden = running;
  drawSteps(project);

  $("hooks").hidden = running || !hasScripts;
  const hooksKey = JSON.stringify(project.episodes);
  if (hooksKey !== drawnHooks) drawHooks(project.episodes, hooksKey);

  $("settings").hidden = running || !hasVideo;
  if (first || before?.state === "empty") fillSettings(project.options);

  $("write").hidden = running || !hasVideo || hasScripts;
  $("write").textContent = stopped ? "Continue" : "Write scripts";
  $("render").hidden = running || !hasScripts;
  $("render").textContent =
    stopped && phase === "video" ? "Continue" : state === "done" ? "Make videos again with changes" : "Make videos";
  $("replan").hidden = running || !hasScripts;

  drawParts(project, before);
  $("log-box").hidden = !project.log;
  $("log-box").open = $("log-box").open || (state === "failed" && before?.state !== "failed");
  $("log").textContent = project.log;

  clearTimeout(timer);
  if (running) timer = setTimeout(refresh, 3000);
}

async function refresh() {
  const id = current?.id;
  if (!id) return;
  try {
    const project = await api("GET", "/projects/" + id);
    if (current?.id !== id) return;
    say("");
    draw(project);
  } catch (error) {
    say(error.message);
    if (current?.id === id) timer = setTimeout(refresh, 5000);
  }
}

function drawSteps({ state, phase, progress }) {
  const steps = STEPS[phase];
  const at = steps.findIndex(([key]) => key === progress.step);
  $("steps").hidden = state !== "running";
  $("steps").replaceChildren(...steps.map(([, label], i) => {
    const percent = i === at && progress.percent !== null ? ` (${progress.percent}%)` : "";
    return element("li", { className: i < at ? "done" : i === at ? "now" : "", textContent: label + percent });
  }));
}

function drawHooks(episodes, key) {
  drawnHooks = key;
  $("hook-list").replaceChildren(...episodes.map((ep) => {
    const id = "hook-" + ep.part;
    const box = element("textarea", { id, value: ep.hook, rows: 2, maxLength: 300 });
    box.dataset.part = ep.part;
    const label = element("label", { htmlFor: id, textContent: `Part ${ep.part}` });
    const title = element("p", { className: "hint", textContent: ep.title, hidden: !ep.title });
    return element("div", {}, label, title, box);
  }));
}

function drawParts(project, before) {
  $("parts").hidden = !project.parts.length;
  // Reload the videos when parts are added, and when a run that may have replaced them ends
  const ended = before?.state === "running" && project.state !== "running";
  const key = JSON.stringify(project.parts);
  if (key === drawnParts && !ended) return;
  drawnParts = key;
  const version = Date.now();
  $("part-list").replaceChildren(...project.parts.map((n) => {
    const url = `/api/projects/${project.id}/parts/${n}?v=${version}`;
    return element("div", { className: "part" },
      element("h3", { textContent: `Part ${n}` }),
      element("video", { src: url + "#t=0.1", controls: true, preload: "metadata", playsInline: true }),
      element("a", { className: "button", href: url + "&download=true", textContent: "Download" }));
  }));
}

function fillSettings(options) {
  $("hook-mode").value = options.hook;
  $("hook-seconds").value = options.hook_seconds;
  $("episode-seconds").value = options.episode_seconds;
  $("source-minutes").value = Math.round(options.source_seconds / 60 * 100) / 100;
}

function readSettings() {
  const form = $("settings");
  if (!form.checkValidity()) {
    form.querySelector("details").open = true;
    form.reportValidity();
    throw new Error("Check the settings");
  }
  return {
    hook: $("hook-mode").value,
    hook_seconds: Number($("hook-seconds").value),
    episode_seconds: Number($("episode-seconds").value),
    source_seconds: Math.max(30, Number($("source-minutes").value) * 60),
  };
}

async function start(phase, replan = false) {
  const id = current.id;
  const options = readSettings();
  if (phase === "video") {
    const hooks = {};
    for (const box of $("hook-list").querySelectorAll("textarea")) hooks[box.dataset.part] = box.value;
    await api("PUT", `/projects/${id}/hooks`, { hooks });
  }
  draw(await api("POST", `/projects/${id}/run`, { phase, replan, options }));
  window.scrollTo(0, 0);
}

// --- adding the video

async function drawInbox() {
  const id = current.id;
  const files = await api("GET", "/inbox");
  $("inbox").hidden = !files.length;
  $("inbox-files").replaceChildren(...files.map((file) => {
    const button = element("button", { className: "item", type: "button" },
      element("span", { textContent: file.name }),
      element("span", { textContent: `${Math.max(1, Math.round(file.size / 1e6))} MB` }));
    button.onclick = () => act(button, async () => {
      $("status").textContent = "Copying the video";
      try {
        draw(await api("POST", `/projects/${id}/source-from-pc`, { name: file.name }));
      } finally {
        if (current?.state === "empty") $("status").textContent = STATES.empty;
      }
    });
    return element("li", {}, button);
  }));
}

function upload(id, file) {
  return new Promise((resolve, reject) => {
    const request = uploading = new XMLHttpRequest(); // fetch cannot report upload progress
    request.open("PUT", `/api/projects/${id}/source`);
    request.upload.onprogress = (e) => {
      const percent = Math.round(e.loaded / e.total * 100);
      $("upload").value = percent;
      $("status").textContent = percent < 100 ? `Uploading ${percent}%` : "Checking the video";
    };
    request.onload = () => {
      let data = null;
      try { data = JSON.parse(request.responseText); } catch { /* handled below */ }
      if (request.status === 200) resolve(data);
      else reject(new Error(errorText(data)));
    };
    request.onerror = () => reject(new Error("The upload was interrupted. Try again."));
    request.onabort = () => reject(new Error("The upload was stopped."));
    request.send(file);
  });
}

$("file").onchange = () => act($("file"), async () => {
  const file = $("file").files[0];
  if (!file) return;
  $("upload").hidden = false;
  try {
    draw(await upload(current.id, file));
  } finally {
    uploading = null;
    $("upload").hidden = true;
    $("upload").value = 0;
    $("file").value = "";
    if (current?.state === "empty") $("status").textContent = STATES.empty;
  }
});

// --- buttons

$("login").onsubmit = (event) => {
  event.preventDefault();
  act(event.submitter, async () => {
    await api("POST", "/login", { code: $("code").value });
    $("code").value = "";
    await route();
  });
};
$("create").onsubmit = (event) => {
  event.preventDefault();
  act(event.submitter, async () => {
    const project = await api("POST", "/projects", { name: $("name").value });
    $("name").value = "";
    location.hash = project.id;
  });
};
$("settings").onsubmit = (event) => event.preventDefault();
$("write").onclick = () => act($("write"), () => start("script"));
$("render").onclick = () => act($("render"), () => start("video"));
$("replan").onclick = () => {
  if (confirm("Write new scripts? This uses Gemini quota. The current videos move to an old folder on the PC.")) {
    act($("replan"), () => start("script", true));
  }
};
$("cancel").onclick = () => {
  if (confirm("Stop this run? You can continue it later.")) {
    act($("cancel"), async () => draw(await api("POST", `/projects/${current.id}/cancel`)));
  }
};
$("delete").onclick = () => {
  if (confirm(`Delete "${current.name}" with its video and all results? This cannot be undone.`)) {
    act($("delete"), async () => {
      const id = current.id;
      $("part-list").replaceChildren(); // lets go of the video files first
      drawnParts = null;
      await api("DELETE", "/projects/" + id);
      location.hash = "";
    });
  }
};
$("back").onclick = () => { location.hash = ""; };

async function route() {
  if (uploading) {
    if (location.hash.slice(1) === current?.id) return;
    if (!confirm("Stop the upload?")) {
      location.hash = current.id;
      return;
    }
    uploading.abort();
  }
  say("");
  try {
    const id = location.hash.slice(1);
    await (id ? openProject(id) : openHome());
  } catch (error) {
    say(error.message);
  }
}
window.onhashchange = route;
window.onbeforeunload = (event) => { if (uploading) event.preventDefault(); };
document.onvisibilitychange = () => {
  if (!document.hidden && current?.state === "running") refresh();
};
route();
