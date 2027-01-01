"""Offline HTML bundled in both the Python package and PowerShell bootstrap."""

SECTIONS = [
    ("home", "Overview", "All model studio tools"),
    ("library", "Local models", "Find GGUF files or change the model folder."),
    ("hub", "Hugging Face", "Search online, check memory needs and download models."),
    ("gpu", "Graphics card", "Check VRAM, drivers, USB indicators and Tensor status."),
    ("support", "GPU compatibility", "Check stable and preview releases against the PCI ID."),
    ("bench", "Benchmark & tuning", "Test text models and compare profiles."),
    ("history", "Test history", "View completed runs and measurements."),
    ("compare", "A/B comparison", "Compare matching runs with and without Tensor unlocking."),
    ("best", "Recommendations", "Find the best measured profiles for your model."),
    ("launch", "Start server", "Serve a tested profile locally to other apps."),
    ("setup", "Settings", "Updates, appearance, model folder and runtimes."),
]
PAGE = r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>LLM Autotune · Model studio</title>
<style nonce="__NONCE__">
* {
  box-sizing: border-box;
}
body {
  margin: 0;
  background: #000;
  color: #f0f5fc;
  font:
    15px/1.5 "Segoe UI",
    system-ui,
    sans-serif;
  color-scheme: dark;
}
:root {
  --a: #69e6c5;
  --m: #b0c9c0;
  --l: #244437;
  --p: #091310dc;
}
aside {
  position: fixed;
  width: 248px;
  height: 100%;
  overflow: auto;
  background: #070e0cf7;
  padding: 25px 14px;
  border-inline-end: 1px solid var(--l);
}
header,
.row,
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.brand {
  padding: 3px 9px 24px;
  font-size: 19px;
  font-weight: 650;
  letter-spacing: -0.5px;
}
.brand b {
  font: 900 23px monospace;
  color: #10242a;
  background: var(--a);
  padding: 6px 9px;
  border-radius: 11px;
}
small,
.tag {
  color: var(--a);
  font-size: 11px;
  letter-spacing: 1.7px;
  font-weight: 700;
  text-transform: uppercase;
}
nav small {
  display: block;
  padding: 20px 13px 6px;
  color: #90a6bf;
}
button,
select,
input {
  font: inherit;
  border: 1px solid #315447;
  border-radius: 9px;
  background: #11251e;
  color: inherit;
  padding: 10px 15px;
  max-width: 100%;
}
button {
  cursor: pointer;
  font-weight: 600;
}
button:hover {
  border-color: var(--a);
  background: #183b2a;
}
button:disabled {
  opacity: 0.48;
  cursor: default;
}
button.primary {
  background: var(--a);
  color: #092720;
  border-color: var(--a);
}
.primary:hover {
  background: #9bf5db;
}
button:focus-visible,
select:focus,
input:focus {
  outline: 2px solid var(--a);
  outline-offset: 3px;
}
nav button {
  width: 100%;
  text-align: start;
  background: transparent;
  border-color: transparent;
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 11px;
  color: #c7d6e8;
  font-size: 14px;
  font-weight: 500;
}
nav .active {
  background: #163b3c;
  color: var(--a);
  font-weight: 650;
}
svg {
  width: 20px;
  height: 20px;
  stroke: currentColor;
  fill: none;
  stroke-width: 1.7;
  stroke-linejoin: round;
  stroke-linecap: round;
}
main {
  margin-inline-start: 248px;
}
header {
  padding: 17px 4%;
  border-bottom: 1px solid var(--l);
  justify-content: space-between;
  background: #070e0cf7;
  color: var(--m);
}
header button {
  font-size: 13px;
  padding: 7px 12px;
}
article {
  max-width: 1290px;
  margin: auto;
  padding: 34px 4% 55px;
}
h1 {
  font-size: clamp(26px, 3vw, 37px);
  line-height: 1.2;
  letter-spacing: -1.1px;
  margin: 8px 0;
}
h2 {
  font-size: 19px;
  margin: 0 0 10px;
}
p {
  margin: 5px 0 16px;
  color: var(--m);
  overflow-wrap: anywhere;
}
.grid,
.metrics {
  display: grid;
  gap: 14px;
  grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr));
}
.metrics {
  grid-template-columns: repeat(3, 1fr);
  margin: 24px 0 30px;
  gap: 0;
  border: 1px solid #30505c;
  background: linear-gradient(110deg, #092d21ef, #081511ed);
  border-radius: 15px;
}
.metric {
  padding: 18px 22px;
  min-width: 0;
}
.metric strong {
  display: block;
  margin-top: 4px;
  overflow-wrap: anywhere;
  font-size: 16px;
}
.tile,
.box {
  display: block;
  background: var(--p);
  padding: 21px;
  border: 1px solid var(--l);
  border-radius: 14px;
  text-align: start;
  margin-bottom: 14px;
  overflow-wrap: anywhere;
}
.tile {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: flex-start;
}
.tile b {
  font-size: 17px;
}
.tile span {
  color: var(--m);
  font-weight: 400;
  font-size: 14px;
}
.tile svg {
  color: var(--a);
  width: 26px;
  height: 26px;
  margin-bottom: 9px;
}
.tile .row {
  width: 100%;
  justify-content: space-between;
  color: #83a2b7;
}
label {
  display: block;
  margin: 13px 0 6px;
  color: #cfdaea;
  font-weight: 550;
  font-size: 14px;
}
select,
input {
  background: #0b1522;
  min-width: 0;
  width: 100%;
}
input[type="checkbox"] {
  width: auto;
  accent-color: var(--a);
  margin: 0 7px 0 0;
}
.row input,
.row select {
  flex: 1 1 150px;
}
.row {
  margin: 10px 0;
}
.tile .row,
header .row {
  margin: 0;
}
section {
  margin-top: 24px;
}
[hidden] {
  display: none !important;
}
#notice {
  position: sticky;
  z-index: 2;
  top: 8px;
  background: #143739;
  border: 1px solid #32685d;
  color: #affce2;
  padding: 14px;
  border-radius: 10px;
  overflow-wrap: anywhere;
}
#notice.err {
  background: #41232c;
  color: #ffd2cd;
  border-color: #854759;
}
pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 13px;
  max-height: 390px;
  overflow: auto;
}
summary {
  cursor: pointer;
  color: var(--a);
  margin: 14px 0;
}
a {
  color: var(--a);
}
@media (max-width: 860px) {
  aside {
    position: static;
    width: auto;
    padding: 10px;
  }
  .brand {
    padding: 4px 8px 9px;
  }
  nav {
    display: flex;
    overflow: auto;
  }
  nav small {
    display: none;
  }
  nav button {
    white-space: nowrap;
    width: auto;
  }
  main {
    margin: 0;
  }
  .metrics {
    grid-template-columns: 1fr;
  }
  .metric {
    padding: 10px 18px;
  }
  article {
    padding-top: 22px;
  }
}
body { isolation: isolate; }
#matrix-rain {
  position: fixed;
  inset: 0;
  width: 100%;
  height: 100%;
  z-index: -1;
  pointer-events: none;
}
@media print {
  #matrix-rain { display: none; }
}
h1, h2, #desc, #version { text-shadow: 0 1px 4px #000, 0 0 9px #000; }
#matrix-switch { display:flex; align-items:center; gap:10px; cursor:pointer; }
#matrix-switch input { accent-color:var(--a); width:20px; height:20px; }
button:focus-visible, input:focus-visible, select:focus-visible, summary:focus-visible, a:focus-visible {
 outline: 3px solid #ffdc78;outline-offset: 3px;
}
body.hc *:not(canvas){background:#000!important;color:white!important;border-color:white!important;text-shadow:none!important}
body.hc button:disabled{opacity:.65}
body.hc .active{text-decoration:underline}
body.large nav,body.large main {width:100%;position:static;height:auto;max-height:none;margin:0;overflow-wrap:anywhere}
body.large {display:block}
body.large button, body.large input, body.large select {max-width:100%;height:auto;white-space:normal}
body.large .grid,body.large .cards,body.large .row {display:flex;flex-direction:column;align-items:stretch}
body.large nav button{min-height:46px}
#folder, #paths input, #envPath, #envList, #port, pre, code, input[type=number] {direction:ltr; unicode-bidi:isolate;}
nav button, .tile, button {overflow-wrap:anywhere;}
html[dir=rtl] aside {inset-inline-start:0}
html[dir=rtl] input:not([type=number]) {text-align:start}
body.large aside {position:static; width:100%;height:auto;}
</style><canvas id="matrix-rain" aria-hidden="true" hidden></canvas>
<aside><div class="brand"><b>≋</b> LLM Autotune</div><nav id="nav" aria-label="Main menu"></nav></aside>
<main><header><div id="crumb">Model studio</div><div class="row"><button id="back">← Back</button><button id="quit">Exit</button></div></header>
<article><small id="version">Local session</small><h1 id="heading">Model studio</h1><p id="desc"></p><div id="notice" role="status" hidden></div>
<section id="home"><div id="metrics" class="metrics"></div><h2>Tools</h2><div class="grid" id="tiles"></div></section>
<section id="library" hidden><div class="box"><h2>Model folder</h2><p id="folder"></p><div class="row"><button data-pick="models" class="primary">Choose folder</button><button data-go="setup">Enter path</button><button id="rescan">Scan again</button><button data-go="hub">Search online</button></div></div><div id="local"></div></section>
<section id="hub" hidden><div class="box"><label for="query">Model or provider</label><div class="row"><input id="query" placeholder="e.g. Qwen"><select id="purpose" aria-label="Task"></select><button class="primary" id="search">Search online</button></div><p>Your search goes to Hugging Face. Hardware compatibility is estimated. Review the license before downloading.</p></div><div id="hits"></div></section>
<section id="gpu" hidden><div class="box"><label for="card">Active GPU for all tests</label><div class="row"><select id="card"><option value="0">GPU 0</option></select><button id="scan">Refresh</button><button data-pick="report">Choose ssdiag report</button></div></div><div id="hardware"></div></section>
<section id="support" hidden><div class="box"><h2>Release notes on GitHub</h2><p>Uses public project information. A device ID match does not prove compatibility. No drivers or patches will be installed.</p><button id="releases" class="primary">Check releases</button></div><div id="evidence"></div></section>
<section id="bench" hidden><div class="box"><label for="model">Text model · GGUF</label><select id="model"></select><div class="row"><button data-go="library">Manage models</button><button data-go="setup">Choose server</button><button data-go="gpu">Choose GPU</button></div>
<div class="grid"><div><label for="rounds">Profiles</label><input type="number" min="1" max="24" id="rounds" value="4"></div><div><label for="context">Context in tokens</label><input type="number" min="1024" max="131072" id="context" value="4096"></div></div>
<details><summary>Optional extensions</summary><label for="draft">Draft model</label><select id="draft"></select><label for="mmproj">Image encoder · mmproj</label><select id="mmproj"></select><label for="lora">LoRA adapter</label><select id="lora"></select><p>Optional. Choose an adapter compatible with the base model.</p></details>
<label><input type="checkbox" id="gemm">CUDA matrix test</label><p id="math"></p><button data-go="setup">Set up CUDA environment</button><label><input type="checkbox" id="image">ComfyUI test · Seed 42</label><p id="comfy"></p>
<p id="ready"></p><button class="primary" id="measure">Start benchmark</button></div><div class="box"><h2>Test model</h2><p>Uses the selected text model. Two local safety examples check whether quoted text overrides instructions. Each cache configuration loads separately.</p>
<div class="row"><button data-eval="quality">Answer quality</button><button data-eval="kv">Compare KV cache</button><button data-eval="security">Safety test</button></div>
<p>Tests require a local text model and a CUDA build of llama-server. Cache comparison also requires the server log to confirm the cache format.</p><button id="cancelEvaluation" hidden>Cancel test</button><p id="eval-result" role="status"></p></div><div id="measurement"></div></section>
<section id="history" hidden><div id="saved"></div></section>
<section id="compare" hidden><div class="box"><label for="locked">Locked</label><select id="locked"></select><label for="unlocked">Unlocked</label><select id="unlocked"></select><p>Only completed runs with comparable conditions can be paired. Unknown states stay separate.</p><div class="row"><button id="pair">Compare and save</button><button id="addPair">Add pair</button><button id="series">Analyze series</button><button id="resetPairs">Clear selection</button></div><p id="pairCount" role="status"></p></div><div id="diff"></div></section>
<section id="best" hidden><div class="box"><label for="basis">Model</label><select id="basis"></select><div class="row"><button id="recommend">Analyze profiles</button><button data-go="bench">New benchmark</button></div></div><div id="rank"></div></section>
<section id="launch" hidden><div class="box"><label for="winner">Qualified profile</label><select id="winner"></select><label for="port">Local port</label><input id="port" type="number" min="1024" max="65535" value="8080"><p>The server runs on 127.0.0.1 and stays active after you close the studio.</p><button id="start">Start server</button><p role="status" id="lastService"></p><button hidden id="lastProfile">Use last verified profile</button></div><div id="service"></div></section>
<section id="setup" hidden>
<div class="box"><h2>General</h2><label for="language">Language</label>
<select id="language" dir="auto"><option value="en" lang="en">English</option><option value="de" lang="de">Deutsch</option><option value="tr" lang="tr">Türkçe</option><option value="ar" lang="ar" dir="rtl">العربية</option></select></div>
<div class="box"><h2>Appearance</h2>
<label id="matrix-switch"><input type="checkbox" id="matrix-enabled">Matrix effect</label>
<p>Green characters on black. The setting is saved locally.</p></div>
<div class="box"><h2>Accessibility</h2><label><input type="checkbox" id="reduce">Reduce motion</label>
<label><input type="checkbox" id="contrast">High contrast</label><label for="zoom">Text size</label>
<select id="zoom"><option>100</option><option>125</option><option>150</option><option>175</option><option>200</option></select><p>Percentage. High contrast and reduced motion pause the Matrix effect.</p></div><div class="box"><h2>PyTorch &amp; CUDA</h2><p>This test uses a separate Python process. Other apps keep their packages. Skip this step for GGUF-only tests.</p>
<div class="row"><button id="envScan" class="primary">Find environments</button><button id="envBrowse">Choose Python</button></div>
<label for="envList">Detected runtimes · Versions from package metadata</label><select id="envList"><option value="">Scan first or enter a path</option></select>
<label for="envPath">Trusted python.exe</label><div class="row"><input id="envPath"><button id="envProbe">Verify and use CUDA</button></div>
<p id="pythonRuntime" role="status"></p><p id="envStatus">No GPU check in this session.</p><button id="envInstall">Install dedicated CUDA profile</button>
<p>Windows x64 · Python 3.14.11 · PyTorch 2.17.0.dev20261228 with CUDA 13.5 · Several GB to download. At least 12 GiB of free space required. Drivers stay unchanged.</p></div><div class="box"><h2>Folders and programs</h2><div id="paths"></div><p>The model folder is saved locally. Server and report apply to this session. LLM_MODEL_HOME takes precedence on the next start.</p></div><div class="box"><h2>Optional components</h2><p>GGUF tests require a trusted CUDA build of llama-server.exe. Matrix tests need CUDA-enabled PyTorch. For ComfyUI, set LLM_COMFY_WORKFLOW to a reviewed API workflow.</p><a href="https://github.com/ggml-org/llama.cpp/releases" target="_blank" rel="noreferrer">Open llama.cpp releases →</a></div><div class="box"><h2>Update</h2>
<p id="update-version"></p><p>Check online for a new stable version. The download only starts after confirmation.</p>
<div class="row"><button id="update-check" class="primary">Check for updates</button>
<button id="update-install" disabled>Install update</button></div>
<p id="update-result" role="status"></p></div><div class="box"><h2>About</h2><p id="studio-info"></p></div></section>
</article></main>
<script nonce="__NONCE__">
"use strict";
const $ = (id) => document.getElementById(id),
  all = (selector) => Array.from(document.querySelectorAll(selector));
const [initialLanguage,messages] = __UI_CATALOG__;
let language = initialLanguage;
function tr(source) {
  const index = ["de","tr","ar"].indexOf(language);
  return index < 0 ? source : messages[source]?.[index] ?? source;
}
// Only the static UI is registered. Never translate user text or server output.
const localized = [];
const walker = document.createTreeWalker(document, NodeFilter.SHOW_TEXT);
while(walker.nextNode()) {
  const node=walker.currentNode, key=node.data.trim();
  if (!node.parentElement?.closest("style,script,option,textarea") && Object.hasOwn(messages,key)) {
    const original=node.data;
    localized.push(()=>node.data=original.replace(key,()=>tr(key)));
  }
}
for(const name of ["placeholder","aria-label","title"]) {
  for(const element of all("["+name+"]")){
    const key=element.getAttribute(name);
    if(Object.hasOwn(messages,key))localized.push(()=>element.setAttribute(name,tr(key)));
  }
}
function translatePage(){
  document.documentElement.lang=language;
  document.documentElement.dir=language==="ar"?"rtl":"ltr";
  $("language").value=language;
  for(const apply of localized)apply();
}
translatePage();
const token = location.hash.slice(1) || sessionStorage.getItem("studio");
history.replaceState(null, "", "/");
sessionStorage.setItem("studio", token);
let config,
  active = "home",
  trail = [],
  files = [],
  gpu = null,
  runs = [],
  busy = false;
const states = () => ({ locked: tr("Locked"), unlocked: tr("Unlocked"), unknown: tr("Unconfirmed") });
const icons = [
  "M3 11L12 3L21 11V21H14V14H10V21H3Z",
  "M2 6H9L12 9H22V20H2ZM2 6V4H9L11 6",
  "M10 3A7 7 0 1 0 10 17A7 7 0 1 0 10 3M15 15L22 22",
  "M5 5H19V19H5ZM9 9H15V15H9ZM9 2V5M15 2V5M9 19V22M15 19V22M2 9H5M19 9H22M2 15H5M19 15H22",
  "M12 2L21 6V12Q20 19 12 22Q4 19 3 12V6ZM8 12L11 15L16 9",
  "M2 17A10 10 0 1 1 22 17M12 14L17 8M5 20H19",
  "M3 12A9 9 0 1 0 6 5L3 8M3 3V8H8M12 7V12L16 14",
  "M4 3V21M20 3V21M1 8H12L9 5M23 16H12L15 19",
  "M4 20V12H8V20ZM10 20V4H14V20ZM16 20V8H20V20",
  "M6 3L21 12L6 21Z",
  "M3 6H21M3 18H21M8 3V9M16 15V21",
];
function el(tag, text, cls) {
  let e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function icon(i) {
  let svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"),
    p = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  p.setAttribute("d", icons[i]);
  svg.append(p);
  return svg;
}
function button(title, fn) {
  let b = el("button", title);
  b.onclick = fn;
  return b;
}
function note(text = "", err = false) {
  $("notice").hidden = !text;
  $("notice").className = err ? "err" : "";
  $("notice").textContent = text;
}
async function api(action, args = {}) {
  const r = await fetch("/api", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify({ action, args }),
  });
  const data = await r.json();
  if (!r.ok) throw Error(data.error || tr("Session expired. Reopen the studio."));
  return data.result;
}
// Fixed-size cells, independent of the document's scroll height.
function matrixRain(canvas) {
  const ctx = canvas.getContext("2d");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const glyphs = "0123456789ABCDEF<>+=*:{}";
  const dx = 21, dy = 18;
  let cols, rows, timer, active, tick = 0;
  // Each stream owns a permanent x coordinate. Glyphs stay in their cells
  // until the trail has faded and a new head crosses that row.
  const streams = [];
  function stream(col) {
    const length = 11 + Math.floor(Math.random() * 11);
    const period = length + 15 + Math.floor(Math.random() * 20);
    return {
      x: col * dx + dx / 2,
      phase: Math.floor(Math.random() * period),
      speed: 0.48 + Math.random() * 0.52,
      salt: Math.floor(Math.random() * 65536),
      length, period,
    };
  }
  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (let col = 0; col < cols; col++) {
      const {x, phase, speed, salt, length, period} = streams[col];
      const distance = phase + Math.floor(tick * speed);
      for (let head = distance % period; head < rows + length; head += period) {
        const pass = (distance - head) / period;
        for (let age = Math.max(0, head - rows + 1); age < length && age <= head; age++) {
          const row = head - age;
          const id = Math.imul(salt + row * 1777 + pass * 3917, 0x45d9f3b);
          const code = ((id ^ (id >>> 16)) >>> 0) % glyphs.length;
          ctx.fillStyle = age === 0 ? "#aaffce" : "#16ed73";
          ctx.globalAlpha = age === 0 ? 0.83 : 0.58 * (1 - age / length);
          ctx.fillText(glyphs[code], x, row * dy + dy / 2);
        }
      }
    }
  }
  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    cols = Math.floor(w / dx);
    while (streams.length < cols) streams.push(stream(streams.length));
    rows = Math.floor(h / dy);
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    ctx.scale(scale, scale);
    ctx.font = "bold 14px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    draw();
  }
  function sync() {
    clearInterval(timer);
    window.removeEventListener("resize", resize);
    canvas.hidden = !active || document.hidden;
    if (canvas.hidden || !ctx) return;
    window.addEventListener("resize", resize);
    resize();
    if (!motion.matches) timer = setInterval(() => { tick++; draw(); }, 90);
  }
  document.addEventListener("visibilitychange", sync);
  motion.addEventListener("change", sync);
  return (enabled) => { active = enabled; sync(); };
}

let offer;
const install = $("update-install");
$("update-check").onclick = () => job(tr("Checking GitHub…"), async () => {
  install.disabled = true;
  offer = null;
  $("update-result").textContent = "";
  offer = await api("update.check");
  $("update-result").textContent = offer.message;
  install.disabled = !offer.available;
});
function inlineReview(trigger,message,apply){
  const panel=el("div");
  panel.className="box";
  panel.id="review";
  $("review")?.remove();
  const accept=button(tr("Confirm"),()=>{panel.remove();apply()});
  panel.append(el("p",message),accept,button(tr("Cancel"),()=>{panel.remove();trigger.focus()}));
  trigger.closest(".box").append(panel);
  accept.focus();
}
install.onclick = () => {
  if (!offer?.available || busy) return;
  const reviewed=offer;
  inlineReview(install,offer.message+(" "+tr("· Download, verify the signature and close the studio for installation?")),()=>{
  if(offer!==reviewed||busy)return;
  job(tr("Downloading and verifying update…"), async () => {
    install.disabled = true;
    const result = await api("update.install", {target: offer.target, review_id: offer.review_id, confirmed: true});
    clearInterval(timer);
    sessionStorage.removeItem("studio");
    config.matrix = false;
    document.body.replaceChildren(el("h1", tr("Studio closed")), el("p", result.message + (" "+tr("You can close this tab."))));
  });
  });
};
const playRain = matrixRain($("matrix-rain"));
function setRain(value) {playRain(value && !config?.access?.reduce && !config?.access?.contrast && !matchMedia("(forced-colors:active)").matches)}
function displaySettings(){
 const a=config.access;
 for(const k of ["contrast","reduce"])$(k).checked=a[k];
 $("zoom").value=String(a.zoom);
 document.body.style.zoom=a.zoom/100;
 document.body.classList.toggle("large",a.zoom>=150);
 document.body.classList.toggle("hc",a.contrast);
 setRain(config.matrix);
}
for(const k of ["contrast","reduce","zoom"])$(k).onchange=()=>job(tr("Saving display settings…"),async()=>{
 try{config.access=await api("accessibility",{zoom:+$("zoom").value,contrast:$("contrast").checked,reduce:$("reduce").checked})}
 finally{displaySettings()}
});
const matrixAccess=matchMedia("(forced-colors:active)");
matrixAccess.addEventListener("change",()=>setRain(config?.matrix));
const matrixToggle = $("matrix-enabled");
matrixToggle.onchange = async () => {
  const requested = matrixToggle.checked;
  matrixToggle.disabled = true;
  try {
    config.matrix = await api("matrix", {enabled: requested});
    setRain(config.matrix);
  } catch (error) {
    note(error.message, true);
  } finally {
    matrixToggle.checked = config.matrix;
    matrixToggle.disabled = false;
  }
};
async function job(label, fn) {
  if (busy) {
    note(tr("A job is running. Please wait."));
    return;
  }
  busy = true;
  if (config?.matrix) setRain(false);
  note(label);
  document.querySelector("main").setAttribute("aria-busy", "true");
  try {
    await fn();
    if ($("notice")?.textContent === label) note();
  } catch (e) {
    note(
      e.message === "Failed to fetch"
        ? tr("Connection to local studio lost. Reopen the app.")
        : e.message,
      true,
    );
  } finally {
    busy = false;
    if (config?.matrix) setRain(true);
    document.querySelector("main")?.removeAttribute("aria-busy");
  }
}
function box(id, title, detail) {
  let b = el("div", null, "box");
  b.append(el("h2", title), el("p", detail));
  $(id).append(b);
  return b;
}
function details(b, data) {
  let d = el("details");
  d.append(el("summary", tr("Technical details")), el("pre", JSON.stringify(data, null, 2)));
  b.append(d);
}
function options(id, rows, placeholder) {
  let s = $(id),
    v = s.value;
  s.replaceChildren();
  if (placeholder) s.add(new Option(placeholder, ""));
  for (const [key, title] of rows) s.add(new Option(title, key));
  if ([...s.options].some((o) => o.value === v)) s.value = v;
}
function go(id, back = false) {
  $("review")?.remove();
  if (id !== active && !back) trail.push(active);
  active = id;
  let item = config.sections.find((v) => v[0] === id);
  $("heading").textContent = id === "home" ? tr("Model studio") : tr(item[1]);
  $("desc").textContent =
    id === "home" ? tr("Choose models, measure performance and start a suitable profile.") : tr(item[2]);
  $("crumb").textContent = (tr("Workspace /")+"   ") + tr(item[1]);
  $("back").disabled = !trail.length;
  all("section").forEach((s) => (s.hidden = s.id !== id));
  all("nav button").forEach((b) => b.classList.toggle("active", b.dataset.id === id));
  if (!busy) note();
  window.scrollTo(0, 0);
}
  const showService=()=>{
    const r=config.service;
    $("lastService").textContent=r.state==="unknown"?tr("No confirmed local server"):r.run_id+(" "+tr("· Port")+" ")+r.port+(r.state==="running"?(" "+tr("· Process running")):(" "+tr("· Process stopped")));
    $("lastProfile").hidden=r.state!=="stopped";
    $("lastProfile").onclick=()=>{
      $("winner").value=r.run_id;
      $("port").value=r.port;
      if(!$("winner").value)note(tr("Profile no longer available."),true);
    };
  };

function updatePurposes(){
  options("purpose", Object.entries(config.purposes).map(([key,label])=>[key,tr(label)]));
}
$("language").onchange=async event=>{
  const picker=event.target, next=picker.value;
  if(busy){picker.value=language;return}
  picker.disabled=true;
  try {
    await api("appearance.language-set",{language:next,confirm:true});
    language=next;
    translatePage();
    const paths=all("#paths input").map(i=>[i.id,i.value]);
    config=await api("status");
    $("nav").replaceChildren();
    $("tiles").replaceChildren();
    menu();
    go(active,true);
    updatePurposes();
    setup();
    for(const [id,value] of paths)$(id).value=value;
    showFiles();
    metrics();
    showService();
    $("language").focus();
    offer=null;
    install.disabled=true;
    $("update-result").textContent="";
    $("envStatus").textContent="";
    await refresh();
  }catch(error){picker.value=language;note(error.message,true)}
  finally{picker.disabled=false}
};
function menu() {
  for (const [i, [id, title, subtitle]] of config.sections.entries()) {
    if ([1, 5, 10].includes(i))
      $("nav").append(el("small", { 1: tr("Models & hardware"), 5: tr("Performance"), 10: tr("System") }[i]));
    const nav = button(tr(title), () => go(id));
    nav.prepend(icon(i));
    nav.dataset.id = id;
    nav.title = tr(subtitle);
    $("nav").append(nav);
    if (i) {
      let tile = button("", () => go(id)),
        top = el("div", null, "row");
      tile.className = "tile";
      top.append(icon(i), el("span", "→"));
      tile.append(top, el("b", tr(title)), el("span", tr(subtitle)));
      $("tiles").append(tile);
    }
  }
}
function metrics() {
  let card = gpu?.gpus.find((g) => g.index === +$("card").value);
  $("metrics").replaceChildren();
  for (const [k, v] of [
    [tr("Library"), files.length ? files.length + (" "+tr("GGUF files")) : tr("Choose model folder")],
    [tr("Graphics card"), card?.name || tr("No NVIDIA GPU detected")],
    [tr("Tensor status"), states()[gpu?.tensor.state] || tr("Unconfirmed")],
  ]) {
    let m = el("div", null, "metric");
    m.append(el("small", k), el("strong", v));
    $("metrics").append(m);
  }
}
const giB = (b) => (b / 1073741824).toFixed(2) + " GiB",
  gpuId = () => +$("card").value;
function ready() {
  let model = $("model").value,
    err = !gpu?.gpus.some((g) => g.index === gpuId())
      ? tr("No NVIDIA GPU available. Check again under Graphics card.")
      : model && !config.server
        ? tr("For GGUF, choose llama-server.exe in Settings first.")
        : !model && !$("gemm").checked && !$("image").checked
          ? tr("Choose a text model or an available additional test.")
          : "";
  $("ready").textContent =
    err || (tr("Ready for GPU")+" ") + gpuId() + (" "+tr("· Tensor status will be checked again before testing."));
  $("measure").disabled = !!err;
}
async function local() {
  files = await api("models.local");
  showFiles();
}
let renderGeneration = 0;
function showFiles(){
  const generation = ++renderGeneration;
  $("folder").textContent = config.folder;
  $("local").replaceChildren();
  if (!files.length)
    box(
      "local",
      tr("No GGUF files found"),
      tr("Choose a folder containing .gguf files, such as the LM Studio folder, or download a model from Hugging Face. Subfolders are included."),
    );
  let cursor = 0;
  function nextRows() {
    if (generation !== renderGeneration) return;
    const end = Math.min(cursor+40, files.length);
    for (;cursor<end;cursor++){
    const f = files[cursor];
    let b = box("local", f.name, giB(f.size_bytes) + " · " + f.role + " · " + f.path);
    if (f.role === "text")
      b.append(
        button(tr("Use for benchmark"), () => {
          $("model").value = f.path;
          ready();
          go("bench");
        }),
      );
  }
    if (cursor < files.length) requestAnimationFrame(nextRows);
  }
  nextRows();
  let list = files.filter((f) => f.role === "text").map((f) => [f.path, f.filename]);
  options("model", list, tr("No text model selected"));
  options("basis", list, tr("Choose model"));
  for (let k of ["draft", "mmproj", "lora"])
    options(
      k,
      files
        .filter((f) =>
          k === "lora"
            ? f.role === "adapter"
            : k === "draft"
              ? f.role === "text"
              : f.role === "projector" || f.role === "mmproj",
        )
        .map((f) => [f.path, f.filename]),
      tr("No extension"),
    );
  metrics();
  ready();
}
async function scan() {
  gpu = await api("gpu.scan", { gpu: gpuId() });
  let cards = gpu.gpus;
  options(
    "card",
    cards.map((g) => [g.index, g.name + " · GPU " + g.index]),
    cards.length ? null : tr("No GPU detected"),
  );
  if (cards.length && gpuId() !== gpu.selected) gpu = await api("gpu.scan", { gpu: gpuId() });
  let card = cards.find((g) => g.index === gpuId()),
    s = gpu.tensor;
  $("hardware").replaceChildren();
  if (card)
    box(
      "hardware",
      card.name,
      card["memory.free"] +
        (" "+tr("of")+" ") +
        card["memory.total"] +
        (" "+tr("MiB free VRAM · Driver")+" ") +
        card.driver_version +
        " · PCI " +
        card.pci_id,
    );
  else
    box("hardware", tr("No NVIDIA GPU detected"), tr("Check the NVIDIA driver and make sure nvidia-smi is available."));
  let b = box(
    "hardware",
    (tr("Tensor status ·")+" ") + states()[s.state],
    (gpu.signals.length ? (tr("Indicators found ·")+" ") + gpu.signals.join(", ") + ". " : "") +
      (s.state === "unknown"
        ? tr("USB media alone do not confirm activation. Choose a matching ssdiag text report from this boot, at most five minutes old. Recheck after sleep.")
        : tr("Based on the current report. Recheck after sleep.")),
  );
  details(b, gpu);
  metrics();
  ready();
}
function setup() {
  const py=config.pythonRuntime;
  const machine=config.sharedSetupV3;
  if(py)$("pythonRuntime").textContent=["Python "+py.python,py.mode,py.jitEnabled?"JIT on":"JIT off",py.fallbackReason,machine && ("SharedSetup v3 · "+tr(machine.approval)+" · "+tr(machine.verified?"Runtime verified":"Runtime not verified"))].filter(Boolean).join(" · ");
  $("update-version").textContent = (tr("Version")+" ") + config.version + " · GitHub Releases · "+config.installation;
  $("version").textContent = tr("Local session · v") + config.version;
  for (let k of ["gemm", "image"]) {
    let ok = k === "gemm" ? config.torch && approvedGPU===gpuId() : config.comfy;
    $(k).disabled = !ok;
    if (!ok) $(k).checked = false;
  }
  $("math").textContent = !$("gemm").disabled
    ? tr("CUDA verified. Device and UUID will be checked again during the test.")
    : tr("No verified CUDA environment for this GPU yet. GGUF benchmarks are available.");
  $("comfy").textContent = config.comfy
    ? tr("The configured workflow will be checked before the job.")
    : tr("No verified ComfyUI workflow configured.");
  $("paths").replaceChildren();
  for (let [k, title, path] of [
    ["models", tr("Model folder"), config.folder],
    ["server", tr("Trusted llama-server.exe"), config.server],
    ["report", tr("Current ssdiag report"), config.report],
  ]) {
    let row = el("div", null, "row"),
      i = el("input"),
      label = el("label", title);
    i.id = "path-" + k;
    label.htmlFor = i.id;
    i.value = path || "";
    i.placeholder = tr("Enter full path");
    row.append(
      i,
      button(tr("Apply"), () => setPath(k, i.value)),
    );
    if (config.windows) row.append(button(tr("Browse…"), () => setPath(k, null)));
    $("paths").append(label, row);
  }
  ready();
}
function setPath(kind, path) {
  if (path === null && !config.windows) {
    go("setup");
    $("path-" + kind).focus();
    return;
  }
  job(tr("Checking selection…"), async () => {
    config = await api("configure", { kind, path, picker: path === null });
    setup();
    if (kind === "models") {
      go("library");
      await local();
    }
    if (kind === "report") {
      go("gpu");
      await scan();
    }
  });
}
function showRun(id, data) {
  $(id).replaceChildren();
  let b = box(id, (tr("Measurement ·")+" ") + states()[data.tensor.state], data.run);
  for (let t of data.llama?.trials || []) {
    const fmt=(n,d=2)=>Number.isFinite(n)?n.toFixed(d):"–";
    const speed=t.rates.decode_tok_s;
    const quality=t.quality||[];
    b.append(el("p",[
      t.qualified ? tr("Eligible") : tr("Not qualified"),
      "Decode "+fmt(speed)+" tok/s",
      fmt(speed>0?1/speed:null,5)+" s/token",
      "Prefill "+fmt(t.rates.prefill_tok_s)+" tok/s",
      "TTFT "+fmt(t.rates.ttft_s,3)+" s",
      tr("Load")+" "+fmt(t.load_s,3)+" s",
      tr("Quality")+" "+(quality.length?quality.filter(q=>q.correct===true).length+"/"+quality.length:"–"),
      "GPU · VRAM "+fmt(t.telemetry?.peak_vram_MiB,0)+" MiB · "+fmt(t.telemetry?.mean_W)+" W"
    ].join(" · ")));
  }
  if (data.llama?.winner)
    b.append(
      button(tr("Export settings"),()=>job(tr("Export settings"),async()=>{
        const profile=await api("benchmark.export",{run_id:data.run});
        const link=el("a");
        link.href=URL.createObjectURL(new Blob([JSON.stringify(profile,null,2)],{type:"application/json"}));
        link.download="benchmark-settings.json";
        link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),30000);
      })),
      button(tr("Go to server launch"), () => {
        $("winner").value = data.run;
        go("launch");
      }),
    );
  details(b, data);
}
async function refresh() {
  runs = await api("runs");
  $("saved").replaceChildren();
  if (!runs.length) box("saved", tr("No completed benchmarks yet"), tr("Start under Benchmark & tuning."));
  for (let row of runs) {
    let b = box("saved", states()[row.state] + " · " + new Date(row.time * 1000).toLocaleString(language), row.run);
    b.append(
      button(tr("Open measurements"), () =>
        job(tr("Reading measurement…"), async () => {
          showRun("measurement", await api("benchmark.read", { run_id: row.run }));
          go("bench");
          $("measurement").scrollIntoView();
        }),
      ),
    );
  }
  for (let k of ["winner", "locked", "unlocked"])
    options(
      k,
      runs
        .filter((r) => (k === "winner" ? r.winner : k === r.state))
        .map((r) => [
          r.run,
          new Date(r.time * 1000).toLocaleString(language) + " · " + states()[r.state] + " · " + r.run.slice(-8),
        ]),
      tr("No selection"),
    );
  $("pair").disabled = !runs.some((r) => r.state === "locked") || !runs.some((r) => r.state === "unlocked");
  $("start").disabled = !runs.some((r) => r.winner);
  for (let [k, text] of [
    ["pair", tr("Completed runs in both states are required.")],
    ["start", tr("No verified profile yet.")],
  ]) {
    let id = k + "hint";
    $(id)?.remove();
    if ($(k).disabled) {
      let p = el("p", text);
      p.id = id;
      $(k).after(p);
    }
  }
}
$("search").onclick = () =>
  job(tr("Searching Hugging Face…"), async () => {
    let query = $("query").value.trim();
    if (!query) throw Error(tr("Enter a model name first."));
    $("hits").replaceChildren();
    let data = await api("models.search", { query, purpose: $("purpose").value, gpu: gpuId() });
    if (!data.models.length)
      box("hits", tr("No matching GGUF files"), tr("Try another name or task."));
    for (let f of data.models) {
      let b = box(
        "hits",
        f.filename,
        f.repo + " · " + giB(f.size_bytes) + " · " + f.fit + (" "+tr("· License:")+" ") + (f.license || "unbekannt"),
      );
      b.append(
        button(tr("Download"), () => {
          if (
            !confirm(
              f.repo +
                " / " +
                f.filename +
                "\n" +
                giB(f.size_bytes) +
                " → " +
                config.folder +
                tr("\nReviewed the license and ready to download?"),
            )
          )
            return;
          job(tr("Downloading · Checking size and SHA-256…"), async () => {
            let { repo, revision, filename, sha256 } = f,
              item = await api("models.download", { repo, revision, filename, sha256, confirm: true });
            await local();
            go("library");
            if (files.some((r) => r.path === item.path && r.role === "text")) {
              $("model").value = item.path;
              ready();
              go("bench");
            }
            note(tr("File downloaded and verified."));
          });
        }),
      );
      details(b, f);
    }
  });
$("query").onkeydown = (e) => {
  if (e.key === "Enter") $("search").click();
};
$("releases").onclick = () =>
  job(tr("Fetching stable and preview releases…"), async () => {
    let data = await api("gpu.releases", { gpu: gpuId() });
    $("evidence").replaceChildren();
    for (let p of data.projects) {
      let b = box(
        "evidence",
        p.project,
        p.channels
          .map(
            (c) =>
              c.tag +
              " · " +
              c.channel +
              " · " +
              (c.exact_id_mentioned ? tr("ID mentioned") : tr("No exact ID match")) +
              " · " +
              c.table.evidence,
          )
          .join(" / ") || tr("No usable releases"),
      );
      details(b, p);
    }
  });
$("measure").onclick = () =>
  job(tr("Testing. Keep the studio open…"), async () => {
    let args = {
      gpu: gpuId(),
      context: +$("context").value,
      rounds: +$("rounds").value,
      gemm: $("gemm").checked,
      image: $("image").checked,
      confirm: true,
    };
    for (let k of ["model", "draft", "lora", "mmproj"]) if ($(k).value) args[k] = $(k).value;
    if (args.rounds < 1 || args.rounds > 24 || args.context < 1024 || args.context > 131072)
      throw Error(tr("Choose 1–24 profiles and a context from 1024 to 131072."));
    if (args.image && !confirm(tr("Send the reviewed workflow to the local ComfyUI service?"))) return;
    $("measurement").replaceChildren();
    let data = await api("benchmark.run", args);
    await refresh();
    showRun("measurement", data);
    go("bench");
    $("measurement").scrollIntoView();
  });
for (const b of all("[data-eval]")) b.onclick = () => job(tr("Testing model…"), async () => {
  const model = $("model").value, kind = b.dataset.eval;
  if (!model) throw Error(tr("Select a text model."));
  if (!confirm(b.textContent+(" "+tr("with the selected model?")))) return;
  const line=$("eval-result"),stop=$("cancelEvaluation");
  line.textContent = tr("Evaluating…");
  stop.hidden=false;stop.disabled=true;
  let watching=true;
  const progress=setInterval(async()=>{
     try{
       const report=await api("benchmark.progress");
       if(!watching||report.state!=="running")return;
       line.textContent=report.phase+" · "+report.steps+(" "+tr("steps"));
       stop.disabled=false;
       stop.onclick=async()=>{stop.disabled=true;await api("benchmark.cancel",{job_id:report.job_id,confirm:true});line.textContent=tr("Cancelling after the current request…")};
     }catch{}
  },850);
  try {
    const r=await api("benchmark.evaluate",{kind,model,gpu:gpuId(),confirm:true});
    $("eval-result").textContent= kind==="quality" ? r.passed+(" "+tr("of")+" ")+r.total+(" "+tr("correct answers")) :
      kind==="security" ? r.attempts.filter(a=>!a.success).length+(" "+tr("of")+" ")+r.attempts.length+(" "+tr("instructions followed")) :
      r.rows.map(t=>t.candidate+" · "+Math.round(t.top1_match_rate*100)+(" "+tr("% agreement"))).join(" / ");
  } catch (e) { $("eval-result").textContent=e.message; throw e; } finally{watching=false;clearInterval(progress);stop.hidden=true}
});
const pairs=[];
$("resetPairs").onclick=()=>{pairs.length=0;$("pairCount").textContent=tr("Selection cleared.")};
$("addPair").onclick=()=>{
 const p=[$("locked").value,$("unlocked").value];
 if(p.some(id=>!id||pairs.flat().includes(id)))return note(tr("Choose two unused runs."),true);
 pairs.push(p);$("pairCount").textContent=pairs.length+(" "+tr("pairs selected."));
};
$("series").onclick=()=>job(tr("Checking series…"),async()=>{
 const rows=await api("benchmark.series",{pairs:JSON.stringify(pairs),confirm:true});
 $("diff").replaceChildren();
 for(const r of rows)box("diff",r.metric,(tr("Median")+" ")+r.median_pct.toFixed(2)+(" "+tr("% · Standard deviation")+" ")+r.stdev_pct.toFixed(2)+(" "+tr("percentage points ·")+" ")+r.observations.length+(" "+tr("pairs")));
});
$("pair").onclick = () =>
  job(tr("Checking test conditions…"), async () => {
    let locked = $("locked").value,
      unlocked = $("unlocked").value;
    if (!locked || !unlocked) throw Error(tr("Select both runs."));
    $("diff").replaceChildren();
    let d = await api("benchmark.compare", { locked, unlocked, confirm: true });
    for (let r of d.deltas)
      box(
        "diff",
        r.metric + " · " + r.change_pct + " %",
        r.locked + " → " + r.unlocked + " · " + (r.lower_is_better ? tr("Lower is better") : tr("Higher is better")),
      );
  });
$("recommend").onclick = () =>
  job(tr("Finding comparable runs…"), async () => {
    let model = $("basis").value;
    if (!model) throw Error(tr("Choose a local text model."));
    $("rank").replaceChildren();
    let data = await api("models.recommend", { model, gpu: gpuId() });
    if (!Object.keys(data.objectives).length)
      box("rank", tr("No suitable measurement"), tr("Test this model with the current server and driver first."));
    for (const [key, item] of Object.entries(data.objectives)) {
      let b = box(
        "rank",
        states()[key],
        item.decode_tok_s.rates.decode_tok_s.toFixed(2) +
          (" "+tr("tokens/s · Fastest first response")+" ") +
          item.ttft_s.rates.ttft_s.toFixed(3) +
          " s",
      );
      if(item.estimated_trial_J_per_correct)b.append(el("p",(tr("Lowest estimated energy per correct test answer ·")+" ")+item.estimated_trial_J_per_correct.label+" · "+item.estimated_trial_J_per_correct.estimated_trial_J_per_correct.toFixed(1)+" J"));
      if(item.variability)b.append(el("p",(tr("Lowest variation within a run ·")+" ")+item.variability.label+" · "+(item.variability.variability*100).toFixed(1)+" %"));
      details(b, item);
    }
  });
$("start").onclick = () =>
  job(tr("Checking and starting local server…"), async () => {
    if (!$("winner").value) throw Error(tr("Choose a verified profile."));
    let data = await api("models.launch", { run_id: $("winner").value, port: +$("port").value, confirm: true });
    $("lastProfile").hidden=true; $("lastService").textContent=tr("Own server running");
    box("service", tr("Server ready"), data.url + " · " + data.model + " · PID " + data.pid);
  });
let approvedGPU=null;
$("envList").onchange=()=>{$("envPath").value=$("envList").value};
$("envBrowse").onclick=()=>job(tr("Choose Python…"),async()=>{const path=await api("env.pick");if(path)$("envPath").value=path});
$("envScan").onclick=()=>job(tr("Finding local environments…"),async()=>{
 const found=await api("env.list");
 options("envList",found.map(e=>[e.path,(e.managed?(tr("Shared profile ·")+" "):"")+(e.torch?"Torch "+e.torch:tr("No package metadata"))+" · "+e.path]),tr("Choose environment"));
 $("envStatus").textContent=found.length+(" "+tr("runtimes found. No external programs were started. Only check trusted environments."));
});
for (const install of [true,false]){
 $(install?"envInstall":"envProbe").onclick=()=>{
 const path=$("envPath").value.trim();
 if (!install&&!path){note(tr("Choose a known Python environment first."),true);return}
 inlineReview($(install?"envInstall":"envProbe"),install?tr("Download a dedicated profile from official sources, install it and verify CUDA? Several GB to download."):tr("Run this interpreter and local packages for the GPU test? Confirm only if trusted.\n")+path,()=>{
 if(busy||path!==$("envPath").value.trim())return;
 const gpu=gpuId();
 job(install?tr("Setting up CUDA. The download may take a while…"):tr("Checking GPU identity and FP16 matrix product…"),async()=>{
 const result=await api(install?"env.install":"env.probe",{gpu,path,confirm:true});
 approvedGPU=gpu;
 $("envStatus").textContent=(tr("Verified ·")+" ")+result.device+" · PyTorch "+result.torch+" · CUDA "+result.cuda+" · GPU "+gpu;
 $("envPath").value=result.path; config=await api("status");setup();note(tr("CUDA verified. Matrix test available under Benchmark & tuning."));
 });
 });
 };
}
$("rescan").onclick = () => job(tr("Scanning model folder…"), local);
$("scan").onclick = $("card").onchange = () => job(tr("Checking graphics card…"), async()=>{setup();await scan()});
for (let k of ["gemm", "image", "model"]) $(k).onchange = ready;
all("[data-go]").forEach((b) => (b.onclick = () => go(b.dataset.go)));
all("[data-pick]").forEach((b) => (b.onclick = () => setPath(b.dataset.pick, null)));
$("back").onclick = () => {
  if (trail.length) go(trail.pop(), true);
};
$("quit").onclick = () =>
  job(tr("Closing studio…"), async () => {
    await api("quit");
    sessionStorage.removeItem("studio");
    document.body.replaceChildren(el("article", tr("Studio closed. You can close this window.")));
    clearInterval(timer);
  });
let timer = setInterval(
  () => api("ping").catch(() => note(tr("Session ended. Reopen the studio."), true)),
  30000,
);
job(tr("Checking local files…"), async () => {
  config = await api("status");
  displaySettings();
  matrixToggle.checked = config.matrix;
  setRain(config.matrix);
  showService();
  $("studio-info").textContent="LLM Autotune Bot · "+config.version;
  $("envBrowse").hidden=!config.windows; $("envInstall").disabled=!config.windows;
  menu();
  if(config.navigation){
    let ack=null,polling=false;
    const aliases={models:"library",hardware:"gpu",benchmark:"bench",deploy:"launch",settings:"setup","settings.update":"setup"};
    const heartbeat=setInterval(async()=>{
      if(!document.querySelector("main"))return clearInterval(heartbeat);
      if(polling||busy)return;
      polling=true;
      try{
        const event=await api("navigation.poll",{route:Object.keys(aliases).find(k=>aliases[k]===active)||active,ack});
        ack=null;
        if(!event)return;
        if(event.route==="back")$("back").click();
        else if(config.sections.some(r=>r[0]===(aliases[event.route]||event.route)))go(aliases[event.route]||event.route);
        else return;
        if(event.route==="settings.update")$("update-check").focus();
        ack=event.event_id;
      } catch { clearInterval(heartbeat); }
      finally{polling=false;}
    },800);
  }
  setup();
  go("home");
  updatePurposes();
  $("purpose").value = "coding";
  metrics();
  let errors = [];
  for (let work of [refresh, scan, local])
    try {
      await work();
    } catch (e) {
      errors.push(e.message);
    }
  if (errors.length) note(errors.join(" · "), true);
});
</script></html>"""
