"use strict";
/* Mini → WebAssembly UI. Plain JS, no build step. */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const miniStr = (s) => '"' + String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
const ms = (v) => (v == null ? "–" : v < 1 ? v.toFixed(2) + " ms" : v < 100 ? v.toFixed(1) + " ms" : Math.round(v) + " ms");
const kb = (n) => (n == null ? "–" : n < 1024 ? n + " B" : (n / 1024).toFixed(1) + " KB");
const englishHtml = (text) => (text || "").split("\n").map((l) => {
  const n = l.match(/^ */)[0].length;
  return `<div style="padding-left:${n * 0.55}em;text-indent:0">${esc(l.trim()) || "&nbsp;"}</div>`;
}).join("");
const fileUrl = (p) => (/^https?:\/\//.test(p) ? p : "/files/" + p.replace(/^\.?\//, ""));

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.remove("show"), 2200);
}
function busy(btn, on) { btn.classList.toggle("busy", on); btn.disabled = on; }

/* ---------------- syntax highlighting ---------------- */
const KW = new Set("let fn return if else while for in true false".split(" "));
const TYPES = new Set("int bool str image list".split(" "));
const BUILTINS = new Set(("print str len contains join save_text fetch select select_attr load new_image copy save " +
  "width height get_pixel set_pixel rgb red green blue min max abs").split(" "));
const MINI_RE = /(\/\/.*$)|("(?:[^"\\]|\\.)*"?)|(\b\d+\b)|([A-Za-z_]\w*)|(->|\.\.|==|!=|<=|>=|&&|\|\||[-+*/%=<>!])/g;

function hlMini(text) {
  let out = "", last = 0, m;
  MINI_RE.lastIndex = 0;
  while ((m = MINI_RE.exec(text))) {
    out += esc(text.slice(last, m.index));
    const [tok, com, str, num, id, op] = m;
    if (com) out += `<span class="c">${esc(tok)}</span>`;
    else if (str) out += `<span class="s">${esc(tok)}</span>`;
    else if (num) out += `<span class="n">${tok}</span>`;
    else if (id) {
      const call = text.slice(MINI_RE.lastIndex).match(/^\s*\(/);
      const cls = KW.has(id) ? "k" : TYPES.has(id) ? "ty" : BUILTINS.has(id) && call ? "b" : call ? "f" : "";
      out += cls ? `<span class="${cls}">${tok}</span>` : tok;
    } else if (op) out += `<span class="o">${esc(tok)}</span>`;
    last = MINI_RE.lastIndex;
    if (tok === "") MINI_RE.lastIndex++;
  }
  return out + esc(text.slice(last));
}
const hlMiniBlock = (src) => src.split("\n").map(hlMini).join("\n");

const WAT_RE = /(;;.*$)|("(?:[^"\\]|\\.)*")|(\$[\w.]+)|(\b(?:i32|i64|f32|f64)\.[\w_]+)|(\b(?:module|func|param|result|local|import|export|memory|data|global|block|loop|end|br_if|br|call|return|unreachable|if|then|else|drop)\b)|(-?\b\d+\b)/g;
function hlWat(src) {
  return src.split("\n").map((line) => {
    let out = "", last = 0, m;
    WAT_RE.lastIndex = 0;
    while ((m = WAT_RE.exec(line))) {
      out += esc(line.slice(last, m.index));
      const [tok, com, str, name, ins, kw, num] = m;
      const cls = com ? "c" : str ? "s" : name ? "wv" : ins ? "wi" : kw ? "wk" : num ? "n" : "";
      out += `<span class="${cls}">${esc(tok)}</span>`;
      last = WAT_RE.lastIndex;
    }
    return out + esc(line.slice(last));
  }).join("\n");
}

/* ---------------- editor ---------------- */
class Editor {
  constructor(root, onRun) {
    root.innerHTML = `<div class="gutter"></div><div class="code-area"><pre aria-hidden="true"></pre>
      <textarea spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off" aria-label="Mini source code"></textarea></div>`;
    this.gutter = $(".gutter", root);
    this.pre = $("pre", root);
    this.ta = $("textarea", root);
    this.errors = [];
    this.ta.addEventListener("input", () => { this.errors = []; this.render(); });
    this.ta.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); onRun(); return; }
      if (e.key === "Tab") {
        e.preventDefault();
        const { selectionStart: a, selectionEnd: b, value } = this.ta;
        this.ta.value = value.slice(0, a) + "    " + value.slice(b);
        this.ta.selectionStart = this.ta.selectionEnd = a + 4;
        this.render();
      }
      if (e.key === "Enter" && !e.metaKey && !e.ctrlKey) {
        const { selectionStart: a, value } = this.ta;
        const lineStart = value.lastIndexOf("\n", a - 1) + 1;
        let indent = value.slice(lineStart).match(/^ */)[0];
        if (value[a - 1] === "{") indent += "    ";
        e.preventDefault();
        this.ta.setRangeText("\n" + indent, a, this.ta.selectionEnd, "end");
        this.render();
      }
    });
  }
  get value() { return this.ta.value; }
  set value(v) { this.ta.value = v; this.errors = []; this.render(); }
  setErrors(errs) { this.errors = errs || []; this.render(); }
  render() {
    const lines = this.ta.value.split("\n");
    const byLine = new Map();
    for (const e of this.errors) if (e.line) (byLine.get(e.line) || byLine.set(e.line, []).get(e.line)).push(e);
    this.pre.innerHTML = lines.map((line, i) => {
      const errs = byLine.get(i + 1);
      if (!errs) return hlMini(line) || " ";
      const e = errs[0];
      const a = Math.max(0, e.col - 1), b = Math.min(line.length, a + (e.length || 1));
      const body = hlMini(line.slice(0, a)) + `<span class="squiggle">${hlMini(line.slice(a, b)) || " "}</span>` + hlMini(line.slice(b));
      return `<span class="line-err">${body || " "}</span>`;
    }).join("\n") + "\n";
    this.gutter.innerHTML = lines.map((_, i) => `<span class="${byLine.has(i + 1) ? "err" : ""}">${i + 1}</span>`).join("");
  }
  select(line, col, length) {
    const lines = this.ta.value.split("\n");
    let pos = 0;
    for (let i = 0; i < line - 1 && i < lines.length; i++) pos += lines[i].length + 1;
    pos += Math.max(0, (col || 1) - 1);
    this.ta.focus();
    this.ta.setSelectionRange(pos, pos + (length || 0));
    const lh = 20, target = (line - 1) * lh;
    const sc = this.ta.closest(".editor");
    if (target < sc.scrollTop || target > sc.scrollTop + sc.clientHeight - 60) sc.scrollTop = target - 80;
  }
}

/* ---------------- top-level navigation ---------------- */
function moveGlider() {
  const sel = $(".tabs [aria-selected=true]"), g = $(".tab-glider");
  g.style.width = sel.offsetWidth + "px";
  g.style.transform = `translateX(${sel.offsetLeft - 3}px)`;
}
function show(view) {
  $$(".tabs [role=tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === view)));
  $$(".view").forEach((v) => v.toggleAttribute("data-active", v.id === "view-" + view));
  moveGlider();
  history.replaceState(null, "", "#" + view);
}
$$(".tabs [role=tab]").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
window.addEventListener("resize", moveGlider);

/* ---------------- playground ---------------- */
const RUNNING_EXAMPLE = `// The running example from the report
fn square(n: int) -> int { return n * n; }

let total = 0;
for i in 1..4 { total = total + square(i); }
print("sum = " + str(total));

// Constant folding: this multiply happens at compile time
print(1024 * 768);
`;

const PHASES = [
  { id: "lexer", name: "Lexer", tab: "tokens", meta: (r) => r.tokens ? `${r.tokens.length} tokens` : "" },
  { id: "parser", name: "Parser", tab: "tree", meta: (r) => r.ast ? `${r.ast.split("\n").filter((l) => !/(^|[─ ])(then|else|condition|body|from|to|items|main)$/.test(l)).length} nodes` : "" },
  { id: "semantic", name: "Semantic", tab: "symbols", meta: (r) => r.symbols ? `${r.symbols.length} symbols` : "" },
  { id: "lowering", name: "Lowering", tab: "wat", meta: (r) => r.ok ? `${r.folds} folded` : "" },
  { id: "codegen", name: "Codegen", tab: "wat", meta: (r) => r.ok ? kb(r.wasm_bytes) + " wasm" : "" },
  { id: "run", name: "Run", tab: "output", meta: (r) => r.runtime_error ? "trapped" : r.ok ? `${r.output.length} lines` : "" },
];

const pg = { result: null, tab: "output", examples: [] };
const editor = new Editor($("#editor"), runPlayground);

function renderPipeline(res, pending) {
  const failed = res && res.errors && res.errors.length ? res.errors[0].phase : null;
  const failIdx = failed ? { lexical: 0, syntax: 1, semantic: 2 }[failed] ?? 2 : -1;
  $("#pipeline").innerHTML = PHASES.map((p, i) => {
    let cls = "phase";
    if (pending) cls += " pending";
    else if (res) {
      if (failIdx === i) cls += " fail";
      else if (failIdx >= 0 && i > failIdx) cls += " skip";
      else if (i === 5 && res.runtime_error) cls += " fail";
      else if (res.timings[p.id] != null) cls += " done";
    }
    if (PHASES.find((q) => q.tab === pg.tab) === p) cls += " current";
    const t = res && res.timings[p.id];
    const meta = res && !pending ? (failIdx === i ? `${res.errors.length} error${res.errors.length > 1 ? "s" : ""}` : p.meta(res)) : "";
    return `<li class="${cls}" data-tab="${p.tab}" tabindex="0" role="button" aria-label="${p.name}">
      <div class="node">${i + 1}</div><div class="name">${p.name}</div>
      <div class="meta">${esc(meta) || "&nbsp;"}</div><div class="time">${t != null && !pending ? ms(t) : "&nbsp;"}</div></li>`;
  }).join("");
}
$("#pipeline").addEventListener("click", (e) => { const li = e.target.closest(".phase"); if (li) setTab(li.dataset.tab); });
$("#pipeline").addEventListener("keydown", (e) => { if (e.key === "Enter") { const li = e.target.closest(".phase"); if (li) setTab(li.dataset.tab); } });

function setTab(tab) {
  pg.tab = tab;
  $$("#subtabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
  renderTab();
  renderPipeline(pg.result);
}
$$("#subtabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));

function renderCounts(r) {
  const counts = { tokens: r?.tokens?.length, symbols: r?.symbols?.length, wat: r?.wat ? r.wat.split("\n").length : null };
  $$("#subtabs button").forEach((b) => {
    const label = b.textContent.replace(/\d+$/, "").trim();
    const n = counts[b.dataset.tab];
    b.innerHTML = esc(label) + (n != null ? `<span class="count">${n}</span>` : "");
  });
}

function errorBoxes(errors) {
  return errors.map((e, i) => `<div class="errbox"><div class="head"><span class="tag">${esc(e.phase)} error</span>
    <span>${esc(e.message)}</span>${e.line ? `<button class="link jump" data-err="${i}">line ${e.line} →</button>` : ""}</div>
    <pre>${esc(e.text)}</pre></div>`).join("");
}

function renderTab() {
  const r = pg.result, body = $("#tabbody");
  if (!r) { body.innerHTML = `<div class="empty">Press <b>Run</b> to compile.</div>`; return; }
  const needOk = (html) => (r.tokens || r.ok ? html : `<div class="empty">Not available: the program did not get this far.</div>`);
  switch (pg.tab) {
    case "output": {
      let html = "";
      if (r.errors.length) {
        html = `<div class="status-line"><span style="color:var(--bad)">✕ ${r.errors.length} error${r.errors.length > 1 ? "s" : ""} — nothing was run</span></div>` + errorBoxes(r.errors);
      } else {
        const total = Object.entries(r.timings).filter(([k]) => k !== "run").reduce((a, [, v]) => a + v, 0);
        html = `<div class="status-line"><span class="okc">✓ compiled</span><span>compile <b>${ms(total)}</b></span>
          <span>run <b>${ms(r.timings.run)}</b></span><span>module <b>${kb(r.wasm_bytes)}</b></span>${r.folds ? `<span>folded <b>${r.folds}</b></span>` : ""}</div>`;
        html += `<div class="console">${r.output.map((l) => `<div class="line">${esc(l)}</div>`).join("") || `<div class="muted">(no output)</div>`}</div>`;
        if (r.runtime_error) html += `<div class="errbox"><div class="head"><span class="tag">runtime trap</span></div><pre>${esc(r.runtime_error)}</pre></div>`;
        const imgs = r.files.filter((f) => /\.(png|jpe?g)$/i.test(f.path));
        if (imgs.length) html += `<div class="section-label">Images written by the program</div><div class="gallery">${imgs.map((f) =>
          `<figure><a href="${f.url}" target="_blank" rel="noopener"><img src="${f.url}" alt="" loading="lazy"></a><figcaption>${esc(f.path)}</figcaption></figure>`).join("")}</div>`;
      }
      body.innerHTML = html;
      $$(".jump", body).forEach((b) => b.addEventListener("click", () => { const e = r.errors[+b.dataset.err]; editor.select(e.line, e.col, e.length); }));
      break;
    }
    case "tokens":
      body.innerHTML = needOk(`<table class="grid"><thead><tr><th>Line:Col</th><th>Kind</th><th>Lexeme</th></tr></thead><tbody>${
        (r.tokens || []).map((t, i) => `<tr data-i="${i}"><td class="pos">${t.line}:${t.col}</td><td><span class="kind ${tokenClass(t)}">${t.kind}</span></td><td>${esc(t.text)}</td></tr>`).join("")
      }</tbody></table>`);
      $$("tbody tr", body).forEach((tr) => tr.addEventListener("click", () => { const t = r.tokens[+tr.dataset.i]; editor.select(t.line, t.col, t.text.length); }));
      break;
    case "tree":
      body.innerHTML = needOk(`<div class="tree">${r.ast ? treeHtml(r.ast) : ""}</div>`);
      break;
    case "symbols":
      body.innerHTML = needOk(`<table class="grid"><thead><tr><th>Scope</th><th>Name</th><th>Type</th><th>Kind</th><th>Depth</th><th>Line</th></tr></thead><tbody>${
        (r.symbols || []).map((s, i) => `<tr data-i="${i}"><td class="pos">${esc(s.function)}</td><td style="color:#f5f5f7">${esc(s.name)}</td>
          <td class="ty">${esc(s.type)}</td><td>${esc(s.kind)}</td><td class="pos">${s.depth}</td><td class="pos">${s.line}</td></tr>`).join("")
      }</tbody></table>`);
      $$("tbody tr", body).forEach((tr) => tr.addEventListener("click", () => { const s = r.symbols[+tr.dataset.i]; editor.select(s.line, 1, 0); }));
      break;
    case "wat":
      body.innerHTML = r.ok ? `<div class="wat-head">WebAssembly text · ${r.wat.split("\n").length} lines · ${kb(r.wasm_bytes)} binary
        <span class="bar-gap"></span><button class="link" id="copy-wat">Copy</button></div><pre class="code">${hlWat(r.wat)}</pre>`
        : `<div class="empty">No WebAssembly: fix the errors first.</div>`;
      $("#copy-wat", body)?.addEventListener("click", () => navigator.clipboard.writeText(r.wat).then(() => toast("WAT copied")));
      break;
    case "english":
      body.innerHTML = r.english ? `<div class="english">${englishHtml(r.english)}</div>` : `<div class="empty">Fix the errors to get an explanation.</div>`;
      break;
  }
}
function tokenClass(t) {
  if (KW.has(t.text)) return "kw";
  if (t.kind === "NUM") return "lit";
  if (t.kind === "STR") return "str";
  if (t.kind === "ID") return "id";
  return "";
}
function treeHtml(text) {
  return text.split("\n").map((line) => {
    const m = line.match(/^([│├└─\s]*)(.*)$/);
    let rest = esc(m[2]);
    rest = rest.replace(/ : (\w+)$/, ' : <span class="tt">$1</span>');
    if (/^(then|else|condition|body|from|to|items|main)$/.test(m[2])) rest = `<span class="tg">${rest}</span>`;
    else rest = rest.replace(/^(\w+)/, '<span class="tn">$1</span>');
    return `<span class="tl">${esc(m[1])}</span>${rest}`;
  }).join("\n");
}

async function runPlayground() {
  const btn = $("#run");
  busy(btn, true);
  renderPipeline(null, true);
  try {
    const r = await api("/api/compile", { source: editor.value, optimize: $("#optimize").checked });
    pg.result = r;
    editor.setErrors(r.errors);
    renderCounts(r);
    if (r.errors.length || r.runtime_error) pg.tab = "output";
    setTab(pg.tab);
  } catch (e) {
    toast("Could not reach the compiler server");
  } finally {
    busy(btn, false);
  }
}
$("#run").addEventListener("click", runPlayground);
$("#optimize").addEventListener("change", () => pg.result && runPlayground());

async function loadExamples() {
  pg.examples = await api("/api/examples");
  const sel = $("#example");
  sel.innerHTML = `<option value="">running example (report)</option>` +
    `<optgroup label="Examples">${pg.examples.filter((e) => !e.file.includes("/errors/")).map((e) => `<option value="${e.file}">${e.file.replace("examples/", "")}</option>`).join("")}</optgroup>` +
    `<optgroup label="Error examples">${pg.examples.filter((e) => e.file.includes("/errors/")).map((e) => `<option value="${e.file}">${e.file.replace("examples/", "")}</option>`).join("")}</optgroup>`;
  sel.addEventListener("change", () => {
    const ex = pg.examples.find((e) => e.file === sel.value);
    editor.value = ex ? ex.source : RUNNING_EXAMPLE;
    runPlayground();
  });
}
function openInPlayground(source) {
  editor.value = source;
  $("#example").value = "";
  show("playground");
  runPlayground();
}

/* ---------------- image studio ---------------- */
const loopOver = (body) => `    for y in 0..height(img) {
        for x in 0..width(img) {
${body}
        }
    }`;
const FILTERS = {
  grayscale: { label: "Grayscale", src: `fn grayscale(img: image) {
${loopOver(`            let p = get_pixel(img, x, y);
            let g = (red(p) * 30 + green(p) * 59 + blue(p) * 11) / 100;
            set_pixel(img, x, y, rgb(g, g, g));`)}
}`, call: "grayscale(img);" },
  invert: { label: "Invert", src: `fn invert(img: image) {
${loopOver(`            let p = get_pixel(img, x, y);
            set_pixel(img, x, y, rgb(255 - red(p), 255 - green(p), 255 - blue(p)));`)}
}`, call: "invert(img);" },
  sepia: { label: "Sepia", src: `fn sepia(img: image) {
${loopOver(`            let p = get_pixel(img, x, y);
            let r = red(p);
            let g = green(p);
            let b = blue(p);
            set_pixel(img, x, y, rgb((r * 393 + g * 769 + b * 189) / 1000,
                                     (r * 349 + g * 686 + b * 168) / 1000,
                                     (r * 272 + g * 534 + b * 131) / 1000));`)}
}`, call: "sepia(img);" },
  brighten: { label: "Brighten", src: `fn brighten(img: image, amount: int) {
${loopOver(`            let p = get_pixel(img, x, y);
            set_pixel(img, x, y, rgb(red(p) + amount, green(p) + amount, blue(p) + amount));`)}
}`, call: "brighten(img, 60);" },
  blur: { label: "Blur", src: `fn blur(img: image) {
    let src = copy(img);
${loopOver(`            let r = 0;
            let g = 0;
            let b = 0;
            for dy in 0..3 {
                for dx in 0..3 {
                    let p = get_pixel(src, x + dx - 1, y + dy - 1);
                    r = r + red(p);
                    g = g + green(p);
                    b = b + blue(p);
                }
            }
            set_pixel(img, x, y, rgb(r / 9, g / 9, b / 9));`)}
}`, call: "blur(img);" },
  edges: { label: "Edges", src: `fn lum(p: int) -> int {
    return (red(p) + green(p) + blue(p)) / 3;
}

fn edges(img: image) {
    let src = copy(img);
${loopOver(`            let gx = lum(get_pixel(src, x + 1, y)) - lum(get_pixel(src, x - 1, y));
            let gy = lum(get_pixel(src, x, y + 1)) - lum(get_pixel(src, x, y - 1));
            let v = 255 - (abs(gx) + abs(gy)) * 3;
            set_pixel(img, x, y, rgb(v, v, v));`)}
}`, call: "edges(img);" },
  pixelate: { label: "Pixelate", src: `fn pixelate(img: image, size: int) {
${loopOver(`            set_pixel(img, x, y, get_pixel(img, x - x % size, y - y % size));`)}
}`, call: "pixelate(img, 12);" },
};
const SAMPLES = [
  "examples/assets/sunset.png", "examples/site/img/art1.png", "examples/site/img/art2.png",
  "examples/site/img/art3.png", "examples/site/img/art4.png",
];
const studio = { src: SAMPLES[0], filter: "sepia", program: "" };

function renderStudioControls() {
  $("#sources").innerHTML = SAMPLES.map((p) => `<button aria-pressed="${p === studio.src}" data-src="${p}" title="${p}"><img src="${fileUrl(p)}" alt=""></button>`).join("") +
    (studio.custom ? `<button aria-pressed="${studio.custom === studio.src}" data-src="${esc(studio.custom)}" title="${esc(studio.custom)}"><img src="${esc(fileUrl(studio.custom))}" alt=""></button>` : "");
  $("#filters").innerHTML = Object.entries(FILTERS).map(([k, f]) => `<button class="chip" aria-pressed="${k === studio.filter}" data-f="${k}">${f.label}</button>`).join("");
}
$("#sources").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  studio.src = b.dataset.src; $("#img-url").value = ""; renderStudioControls(); applyFilter();
});
$("#filters").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  studio.filter = b.dataset.f; renderStudioControls(); applyFilter();
});
$("#img-url").addEventListener("change", (e) => {
  const v = e.target.value.trim(); if (!v) return;
  studio.custom = studio.src = v; renderStudioControls(); applyFilter();
});
const drop = $("#drop");
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("over")));
drop.addEventListener("drop", (e) => { e.preventDefault(); if (e.dataTransfer.files[0]) uploadImage(e.dataTransfer.files[0]); });
$("#upload").addEventListener("change", (e) => e.target.files[0] && uploadImage(e.target.files[0]));
function uploadImage(file) {
  const reader = new FileReader();
  reader.onload = async () => {
    const r = await api("/api/upload", { name: file.name, data: reader.result });
    studio.custom = studio.src = r.path; renderStudioControls(); applyFilter();
  };
  reader.readAsDataURL(file);
}

function studioProgram() {
  const f = FILTERS[studio.filter];
  const out = `out/studio/${studio.filter}.png`;
  return `// Image Studio: ${f.label}, written in Mini
${f.src}

let img = load(${miniStr(studio.src)});
print(str(width(img)) + " x " + str(height(img)) + " pixels");
${f.call}
save(img, ${miniStr(out)});
`;
}

async function applyFilter() {
  const btn = $("#apply");
  busy(btn, true);
  studio.program = studioProgram();
  $("#studio-code pre").innerHTML = hlMiniBlock(studio.program);
  try {
    const r = await api("/api/compile", { source: studio.program });
    if (!r.ok || r.runtime_error) {
      $("#compare").innerHTML = `<div style="width:100%">${r.errors.length ? errorBoxes(r.errors) : `<div class="errbox"><div class="head"><span class="tag">runtime</span></div><pre>${esc(r.runtime_error)}</pre></div>`}</div>`;
      $("#studio-stats").innerHTML = "";
      return;
    }
    const after = r.files[r.files.length - 1].url;
    const before = r.loaded[0] ? r.loaded[0].url : fileUrl(studio.src);
    const [w, h] = (r.output[0] || "0 x 0").split(" x ").map((s) => parseInt(s, 10));
    showCompare(before, after);
    const compile = ["lexer", "parser", "semantic", "lowering", "codegen"].reduce((a, k) => a + (r.timings[k] || 0), 0);
    $("#studio-stats").innerHTML = [
      [(w * h).toLocaleString("en-IN"), "", "pixels processed"],
      [ms(compile).replace(" ms", ""), "ms", "to compile"],
      [ms(r.timings.run).replace(" ms", ""), "ms", "to run (incl. file I/O)"],
      [kb(r.wasm_bytes).split(" ")[0], kb(r.wasm_bytes).split(" ")[1], "WebAssembly module"],
    ].map(([v, u, l]) => `<div class="stat"><div class="v">${v}<small>${u}</small></div><div class="l">${l}</div></div>`).join("");
    if (r.notes.length) toast(r.notes[0]);
  } catch (e) {
    toast("Could not reach the compiler server");
  } finally {
    busy(btn, false);
  }
}
function showCompare(before, after) {
  const c = $("#compare");
  c.innerHTML = `<div class="frame"><img src="${before}" alt="Original image"><div class="after"><img src="${after}" alt="Filtered image"></div>
    <div class="handle"></div><span class="label l">Before</span><span class="label r">After · ${FILTERS[studio.filter].label}</span>
    <input type="range" min="0" max="100" value="50" aria-label="Compare before and after"></div>`;
  const frame = $(".frame", c), range = $("input", c);
  const set = (v) => frame.style.setProperty("--cut", v + "%");
  set(50);
  range.addEventListener("input", () => set(range.value));
}
$("#apply").addEventListener("click", applyFilter);
$("#studio-open").addEventListener("click", (e) => { e.preventDefault(); openInPlayground(studio.program); });

/* ---------------- scraper ---------------- */
const PRESETS = [
  { label: "Quotes", url: "https://quotes.toscrape.com/", sel: ".quote .text", attr: "" },
  { label: "Quote authors", url: "https://quotes.toscrape.com/", sel: ".quote .author", attr: "" },
  { label: "Book covers", url: "https://books.toscrape.com/", sel: "article.product_pod img", attr: "src" },
  { label: "Book titles", url: "https://books.toscrape.com/", sel: "article.product_pod h3 a", attr: "title" },
  { label: "Offline gallery", url: "examples/site/index.html", sel: ".card img", attr: "src" },
];
const scr = { items: [], program: "" };
$("#presets").innerHTML = PRESETS.map((p, i) => `<button type="button" class="chip" data-i="${i}">${p.label}</button>`).join("");
$("#presets").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const p = PRESETS[+b.dataset.i];
  $("#s-url").value = p.url; $("#s-sel").value = p.sel; $("#s-attr").value = p.attr;
  $$("#presets .chip").forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
  scrape();
});
$("#scrape-filter").innerHTML = Object.entries(FILTERS).map(([k, f]) => `<option value="${k}" ${k === "grayscale" ? "selected" : ""}>${f.label}</option>`).join("");

function scrapeProgram() {
  const url = $("#s-url").value.trim(), sel = $("#s-sel").value.trim(), attr = $("#s-attr").value.trim();
  const pick = attr ? `select_attr(page, ${miniStr(sel)}, ${miniStr(attr)})` : `select(page, ${miniStr(sel)})`;
  return `// Scrape ${url}
let page = fetch(${miniStr(url)});
let items = ${pick};
for item in items {
    print(item);
}
`;
}
async function scrape(e) {
  e?.preventDefault();
  if (!$("#s-url").value.trim() || !$("#s-sel").value.trim()) return;
  const btn = $("#scrape");
  busy(btn, true);
  scr.program = scrapeProgram();
  $("#scrape-code").innerHTML = hlMiniBlock(scr.program);
  $("#scrape-results").innerHTML = `<div class="empty"><span class="thinking"><i></i><i></i><i></i></span> Fetching the page…</div>`;
  try {
    const r = await api("/api/compile", { source: scr.program });
    $("#scrape-time").textContent = r.timings.run != null ? "· " + ms(r.timings.run) : "";
    if (!r.ok || r.runtime_error) {
      $("#scrape-results").innerHTML = r.errors.length ? errorBoxes(r.errors)
        : `<div class="errbox"><div class="head"><span class="tag">runtime error</span></div><pre>${esc(r.runtime_error)}</pre></div>`;
      $("#scrape-count").textContent = ""; $("#scrape-images").disabled = true;
      return;
    }
    scr.items = r.output;
    scr.attr = $("#s-attr").value.trim();
    const images = scr.items.filter((s) => /\.(png|jpe?g|gif|webp)(\?|$)/i.test(s));
    $("#scrape-count").textContent = `· ${scr.items.length} found`;
    $("#scrape-images").disabled = images.length === 0;
    $("#scrape-results").innerHTML = scr.items.length ? `<ol class="items">${scr.items.map((s, i) =>
      `<li style="animation-delay:${Math.min(i, 20) * 25}ms">${images.includes(s) ? `<span class="url">${esc(s)}</span>` : esc(s)}</li>`).join("")}</ol>`
      : `<div class="empty">Nothing matched that selector.</div>`;
  } catch (err) {
    toast("Could not reach the compiler server");
  } finally {
    busy(btn, false);
  }
}
$("#scrape-form").addEventListener("submit", scrape);

$("#scrape-images").addEventListener("click", async () => {
  const btn = $("#scrape-images"), key = $("#scrape-filter").value, f = FILTERS[key];
  const url = $("#s-url").value.trim(), sel = $("#s-sel").value.trim(), attr = $("#s-attr").value.trim() || "src";
  const program = `// Scrape -> download -> ${f.label}, all in Mini
${f.src}

let urls = select_attr(fetch(${miniStr(url)}), ${miniStr(sel)}, ${miniStr(attr)});
let n = 0;
for url in urls {
    if (n < 8) {
        let img = load(url);
        ${f.call}
        save(img, "out/scraped/" + str(n + 1) + ".png");
    }
    n = n + 1;
}
print(str(min(n, 8)) + " of " + str(n) + " images filtered");
`;
  scr.program = program;
  $("#scrape-code").innerHTML = hlMiniBlock(program);
  busy(btn, true);
  $("#scrape-results").innerHTML = `<div class="empty"><span class="thinking"><i></i><i></i><i></i></span> Downloading and filtering in WebAssembly…</div>`;
  try {
    const r = await api("/api/compile", { source: program });
    if (!r.ok || r.runtime_error) {
      $("#scrape-results").innerHTML = r.errors.length ? errorBoxes(r.errors) : `<div class="errbox"><pre>${esc(r.runtime_error)}</pre></div>`;
      return;
    }
    $("#scrape-time").textContent = "· " + ms(r.timings.run);
    $("#scrape-count").textContent = "· " + (r.output[0] || "");
    $("#scrape-results").innerHTML = `<div class="pairs">${r.files.map((file, i) => `<figure class="pair" style="animation-delay:${i * 40}ms">
      <div class="imgs"><img src="${file.url}" alt="Filtered image ${i + 1}"><img class="orig" src="${r.loaded[i] ? r.loaded[i].url : ""}" alt="Original image ${i + 1}"></div>
      <figcaption><span>#${i + 1}</span><span>hover: original</span></figcaption></figure>`).join("")}</div>`;
  } catch (e) {
    toast("Could not reach the compiler server");
  } finally {
    busy(btn, false);
  }
});
$("#scrape-code").innerHTML = `<span class="c">// The Mini program for your query appears here.</span>`;

/* ---------------- AI ---------------- */
const IDEAS = ["make the sunset image black and white", "invert the colours of the sunset", "give the sunset a sepia look"];
$("#ai-ideas").innerHTML = IDEAS.map((t) => `<button type="button" class="chip">${t}</button>`).join("");
$("#ai-ideas").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { $("#ai-text").value = b.textContent; $("#ai-text").focus(); } });
$("#ai-text").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#ai-form").requestSubmit(); } });

async function loadProviders() {
  const p = await api("/api/providers");
  const names = { gemini: "Gemini", anthropic: "Claude", openai: "OpenAI", demo: "Demo (offline)" };
  $("#provider").innerHTML = p.available.map((k) => `<option value="${k}" ${k === p.default ? "selected" : ""}>${names[k] || k}</option>`).join("");
}

function step(cls, bullet, title, body = "") {
  const li = document.createElement("li");
  li.className = "step " + cls;
  li.innerHTML = `<span class="bullet">${bullet}</span><h3>${title}</h3>${body}`;
  $("#timeline").appendChild(li);
  li.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  return li;
}
function markTypos(html, report) {
  const m = report.match(/'(\w+)'/);
  return m ? html.replace(new RegExp(`\\b${m[1]}\\b`, "g"), `<span class="typo">${m[1]}</span>`) : html;
}

$("#ai-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const request = $("#ai-text").value.trim();
  if (!request) return;
  const btn = $("#ai-go");
  busy(btn, true);
  $("#timeline").innerHTML = "";
  let waiting = null, lastCode = null;
  try {
    const resp = await fetch("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request, provider: $("#provider").value }),
    });
    const reader = resp.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const ev = JSON.parse(buf.slice(0, nl));
        buf = buf.slice(nl + 1);
        if (ev.type === "asking") {
          waiting = step("info", ev.attempt, `Attempt ${ev.attempt} <span class="muted">· asking ${esc(ev.provider)}</span> <span class="thinking"><i></i><i></i><i></i></span>`);
        } else if (ev.type === "code") {
          $(".thinking", waiting)?.remove();
          lastCode = document.createElement("div");
          lastCode.className = "card";
          lastCode.innerHTML = `<pre class="code">${hlMiniBlock(ev.source)}</pre>`;
          waiting.appendChild(lastCode);
          lastCode.dataset.source = ev.source;
        } else if (ev.type === "rejected") {
          waiting.classList.replace("info", "bad");
          $("h3", waiting).innerHTML = `Attempt ${ev.attempt} <span class="muted">· rejected by the compiler${ev.retrying ? " — errors sent back to the model" : ""}</span>`;
          $("pre", lastCode).innerHTML = markTypos($("pre", lastCode).innerHTML, ev.report);
          const err = document.createElement("div");
          err.className = "card err";
          err.innerHTML = `<pre class="code">${esc(ev.report)}</pre>`;
          waiting.appendChild(err);
        } else if (ev.type === "accepted") {
          waiting.classList.replace("info", "good");
          $("h3", waiting).innerHTML = `Attempt ${ev.attempt} <span class="muted">· accepted — type-checked and compiled</span>
            <span class="bar-gap"></span><button class="link" id="ai-open">Open in Playground →</button>`;
          const src = lastCode.dataset.source;
          $("#ai-open").addEventListener("click", () => openInPlayground(src));
        } else if (ev.type === "result") {
          const imgs = (ev.files || []).filter((f) => /\.(png|jpe?g)$/i.test(f.path));
          const before = ev.loaded && ev.loaded[0];
          step("good", "✓", `Ran as WebAssembly <span class="muted">· ${ms(ev.timings.run)}</span>`,
            `<div class="card"><div class="console">${ev.output.map((l) => `<div class="line">${esc(l)}</div>`).join("")}</div>
             ${imgs.length ? `<div class="gallery">${before ? `<figure><img src="${before.url}" alt=""><figcaption>before</figcaption></figure>` : ""}${imgs.map((f) =>
               `<figure><img src="${f.url}" alt=""><figcaption>${esc(f.path)}</figcaption></figure>`).join("")}</div>` : ""}</div>
             <div class="card"><div class="section-label">The program, explained back in English</div><div class="english">${englishHtml(ev.english)}</div></div>`);
        } else if (ev.type === "gave_up") {
          step("bad", "!", `Gave up after ${ev.attempts} attempts`, `<p class="muted">The compiler never accepted the model's program, so nothing ran.</p>`);
        } else if (ev.type === "ai_error") {
          if (waiting) waiting.classList.replace("info", "bad");
          step("bad", "!", "The AI provider returned an error", `<div class="card err"><pre class="code">${esc(ev.message)}</pre></div>`);
        }
      }
    }
  } catch (err) {
    toast("Could not reach the compiler server");
  } finally {
    busy(btn, false);
  }
});

/* ---------------- start ---------------- */
editor.value = RUNNING_EXAMPLE;
renderPipeline(null);
renderStudioControls();
loadExamples().catch(() => toast("Server not reachable"));
loadProviders().catch(() => {});
runPlayground();
const start = location.hash.slice(1);
show(["playground", "studio", "scraper", "ai"].includes(start) ? start : "playground");
requestAnimationFrame(moveGlider);
applyFilter();
