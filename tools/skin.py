"""Write v2/index.html: the viewer with Yarden Amir's skin (design system v2 + the yarden-design skill).

The skeleton (index.html) is not changed. This script copies it and:
  - swaps the fonts for the design system's (EB Garamond, IBM Plex Mono);
  - adds one skin stylesheet after the page's own: colour tokens, square corners, tape labels,
    hang tags, hand-ruled lines, paper grain, the ink primary button with the engraving hatch;
  - recolours the 3D stage as a line drawing (white ground, birch plate, ink grid, docks and edges),
    reading the colours from the skin's CSS tokens so light and dark themes both work;
  - marks the current move in the laser's red;
  - adds the no-orphans script.
Every swap must match exactly once, so a change in index.html makes the build fail loudly.

usage: python3 tools/skin.py   (from the repo root)
"""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "index.html")
OUT = os.path.join(ROOT, "v2", "index.html")
NO_ORPHANS = os.path.join(ROOT, "tools", "no-orphans.js")

SKIN_CSS = r"""
/* ---- skin: Yarden Amir, design system v2. Surface only; the layout above is untouched. ---- */
:root {
  --bg: #ffffff; --panel: #ffffff; --ink: #262422; --muted: #5f5a52; --line: #2624222e; --chip: #f1e9dc;
  --accent: #262422; --accent-ink: #ffffff; --on-ink: #ffffff; --hatch: #4a4642;
  --stage: #ffffff; --stage-ink: #262422; --stage-muted: #5f5a52; --stage-panel: #ffffffeb;
  --plate: #f1e9dc; --grid: #2624221f; --edge: #26242240; --dock: #262422; --mark: #262422;
  --laser: #e5322b; --warning: #f2c200;
  --ok: #262422; --warn: #262422; --bad: #e5322b; --note: #5f5a52;
  --rule-hand: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='4' preserveAspectRatio='none'%3E%3Cpath d='M0 2.1 C60 1.4 110 2.7 170 2 S290 1.3 330 2.3 S380 2.6 400 1.9' fill='none' stroke='%23262422' stroke-opacity='.5' stroke-width='1.1' stroke-linecap='round'/%3E%3C/svg%3E");
  --grain: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 .15 0 0 0 0 .14 0 0 0 0 .13 0 0 0 .07 0'/%3E%3C/filter%3E%3Crect width='220' height='220' filter='url(%23n)'/%3E%3C/svg%3E");
  --f-display: "EB Garamond", Garamond, "Times New Roman", serif;
  --f-body: "EB Garamond", Garamond, "Times New Roman", serif;
  --f-mono: "IBM Plex Mono", ui-monospace, Menlo, monospace;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #262422; --panel: #262422; --ink: #f1e9dc; --muted: #bdb4a6; --line: #f1e9dc33; --chip: #312e2b;
    --accent: #f1e9dc; --accent-ink: #262422; --on-ink: #262422; --hatch: #cfc6b8;
    --stage: #262422; --stage-ink: #f1e9dc; --stage-muted: #bdb4a6; --stage-panel: #262422eb;
    --plate: #312e2b; --grid: #f1e9dc24; --edge: #f1e9dc40; --dock: #f1e9dc; --mark: #f1e9dc;
    --ok: #f1e9dc; --warn: #f1e9dc; --bad: #e5322b; --note: #bdb4a6;
    --rule-hand: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='4' preserveAspectRatio='none'%3E%3Cpath d='M0 2.1 C60 1.4 110 2.7 170 2 S290 1.3 330 2.3 S380 2.6 400 1.9' fill='none' stroke='%23f1e9dc' stroke-opacity='.5' stroke-width='1.1' stroke-linecap='round'/%3E%3C/svg%3E");
    color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #262422; --panel: #262422; --ink: #f1e9dc; --muted: #bdb4a6; --line: #f1e9dc33; --chip: #312e2b;
  --accent: #f1e9dc; --accent-ink: #262422; --on-ink: #262422; --hatch: #cfc6b8;
  --stage: #262422; --stage-ink: #f1e9dc; --stage-muted: #bdb4a6; --stage-panel: #262422eb;
  --plate: #312e2b; --grid: #f1e9dc24; --edge: #f1e9dc40; --dock: #f1e9dc; --mark: #f1e9dc;
  --ok: #f1e9dc; --warn: #f1e9dc; --bad: #e5322b; --note: #bdb4a6;
  --rule-hand: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='4' preserveAspectRatio='none'%3E%3Cpath d='M0 2.1 C60 1.4 110 2.7 170 2 S290 1.3 330 2.3 S380 2.6 400 1.9' fill='none' stroke='%23f1e9dc' stroke-opacity='.5' stroke-width='1.1' stroke-linecap='round'/%3E%3C/svg%3E");
  color-scheme: dark;
}
body { background-color: var(--bg); background-image: var(--grain); font: 15px/1.45 var(--f-body); }
:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
h1, h2, .brand h1, .filehead .name, dialog.send h2 { text-wrap: balance; }
p, .note, .check p { text-wrap: pretty; }

/* square edges everywhere: the system's only curves are circles */
.stage, .rail, .side, .check, .tool, .tool .chip, .code, .thumb, .seg, .legend, .hud, .btn, .drop,
dialog.send, dialog.send input[type="text"], dialog.send input[type="password"], dialog.send .status,
.stack, .prog, .dual .track, .dual .fill, .legend .sw, .legend .ramp, .keyrow i { border-radius: 0; }

/* header: the mark is a tape label, the title is set in the display face */
.mark { background: var(--ink); color: var(--on-ink); font: 700 14px/1 var(--f-mono); letter-spacing: .01em; padding: 7px 9px 6px; transform: rotate(-.6deg); }
.brand h1 { font: 500 26px/1.05 var(--f-display); letter-spacing: 0; }
.brand .sub { font: 13px/1.4 var(--f-mono); }

/* buttons: ink outline; the primary action is an ink fill that turns to an engraving hatch on hover */
.btn { font: 500 13px/1.2 var(--f-mono); background: var(--panel); border: 1px solid var(--ink); padding: 7px 12px; }
.btn:hover { border-color: var(--ink); background: var(--chip); }
.btn.primary { background: var(--ink); border-color: var(--ink); color: var(--on-ink); }
.btn.primary:hover { filter: none; background: repeating-linear-gradient(45deg, var(--ink) 0 2.4px, var(--hatch) 2.4px 4.8px); }
.btn:disabled:hover { border-color: var(--ink); background: var(--panel); }

/* the stage: a line drawing on a white ground; panels on it are white with an ink outline */
.stage { background: var(--stage); border: 1px solid var(--ink); }
.seg { background: var(--stage-panel); border: 1px solid var(--ink); }
.seg button, .seg label, .seg select { color: var(--stage-ink); font: 12.5px var(--f-mono); }
.seg button[aria-pressed="true"] { background: var(--ink); color: var(--on-ink); }
.seg button + button, .seg label + label { border-left: 1px solid var(--line); }
.seg input[type="checkbox"] { accent-color: var(--ink); }
.legend { background: var(--stage-panel); border: 1px solid var(--ink); color: var(--stage-ink); }
.legend .li { color: var(--stage-ink); font: 12px var(--f-mono); }
.legend .sw { border: 1px solid var(--ink); }
.legend .rampnums { color: var(--stage-muted); }
.hud { background: var(--stage-panel); border: 1px solid var(--ink); color: var(--stage-ink); }
.hud b { color: var(--stage-ink); font-weight: 700; }
.hud .k { color: var(--stage-muted); }
.banner { background: var(--stage-panel); border: 1px solid var(--ink); color: var(--stage-ink); border-radius: 0; font-family: var(--f-mono); }
.drop, .loading { background: color-mix(in srgb, var(--stage) 90%, transparent); color: var(--stage-ink); }
.drop { border: 2px dashed var(--ink); font: 500 22px var(--f-display); }
.prog { background: var(--line); }
.prog i { background: var(--ink); }
.loading .err { color: var(--ink); }

/* section labels become tape: white Plex Mono 700 caps on an ink bar, stuck on at a slight angle */
.panel h3, .rail .lbl, .legend h4 {
  display: inline-block; align-self: flex-start; justify-self: start; width: max-content;
  background: var(--ink); color: var(--on-ink); font: 700 12px/1 var(--f-mono); text-transform: uppercase;
  letter-spacing: .01em; padding: 6px 9px 5px; transform: rotate(-.6deg);
}
.panel > div:nth-of-type(even) > h3, .rail .lbl:nth-of-type(even) { transform: rotate(.5deg); }
.legend h4 { margin-bottom: 8px; font-size: 11px; }

/* rail and sliders */
.rail { background: var(--panel); border: 1px solid var(--ink); }
.rail .read, .rail .read b { font-family: var(--f-mono); }
.dual .track { background: var(--line); }
.dual .fill { background: var(--ink); }
.dual input::-webkit-slider-thumb { background: var(--ink); border: 2px solid var(--panel); border-radius: 0; }
.dual input::-moz-range-thumb { background: var(--ink); border: 2px solid var(--panel); border-radius: 0; }
.mv { accent-color: var(--ink); }

/* the inspection column: tabs and table rows sit on hand-ruled lines */
.side { background: var(--panel); border: 1px solid var(--ink); }
.tabs { border-bottom: 0; background: var(--rule-hand) left bottom / 100% 4px no-repeat; }
.tabs button { font: 500 13px var(--f-mono); color: var(--muted); }
.tabs button[aria-selected="true"] { color: var(--ink); border-bottom: 2px solid var(--ink); }
.cmds td { border-bottom: 0; background: var(--rule-hand) left bottom / 100% 4px no-repeat; }
.kv dt, .tool dt { font: 12px var(--f-mono); color: var(--muted); }
.filehead .name { font: 500 19px/1.2 var(--f-display); }
.filehead p { font: 12.5px/1.45 var(--f-mono); }
.thumb { background: var(--chip); border: 1px solid var(--ink); }
.note, .check p { font-size: 14px; }
.stack { background: var(--chip); border: 1px solid var(--ink); }
.keyrow { font: 12px var(--f-mono); }

/* counts and check pills become hang tags; a status tag's punched hole carries the machine's colour */
.count, .pill {
  position: relative; display: inline-block; border: 1px solid var(--ink); border-radius: 0; background: var(--panel); color: var(--ink);
  font: 500 11.5px/1 var(--f-mono); padding: 5px 9px 5px 21px;
}
.count { min-width: 0; padding: 2px 6px 2px 17px; line-height: 14px; margin-left: 6px; }
.count::before, .pill::before {
  content: ""; position: absolute; left: 7px; top: 50%; width: 6px; height: 6px; margin-top: -3px;
  border-radius: 50%; border: 1px solid var(--ink); background: var(--panel);
}
.count::before { left: 5px; }
.count.bad, .pill.error { background: var(--panel); color: var(--ink); }
.count.bad::before, .pill.error::before { background: var(--laser); border-color: var(--laser); }
.count.warn, .pill.warn { background: var(--warning); color: #262422; border-color: #262422; }
.count.warn::before, .pill.warn::before { background: var(--panel); border-color: #262422; }
.pill.note, .pill.ok { background: var(--panel); color: var(--ink); }

/* checks: square cards with an ink outline; the severity is a word and a small status mark, not a coloured rail */
.check { border: 1px solid var(--ink); padding: 10px 12px; }
.check::before { display: none; }
.check .t { font: 600 15px/1.3 var(--f-body); }
.check .t .sev { font: 700 10.5px var(--f-mono); letter-spacing: .01em; color: var(--ink); display: inline-flex; align-items: center; gap: 6px; }
.check.error .sev::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--laser); }
.check.warn .sev { background: var(--warning); color: #262422; padding: 3px 6px; }
.check.error .sev, .check.note .sev, .check.ok .sev { color: var(--ink); }
.check a, .linkbtn { color: var(--ink); text-decoration: underline; }

/* tools and code */
.tool { border: 1px solid var(--ink); }
.tool .chip { border: 1px solid var(--ink); }
.tool .nm { font: 600 15px/1.3 var(--f-body); }
.tool dd, .kv dd { font-family: var(--f-mono); }
.code { background: var(--panel); border: 1px solid var(--ink); }
.code .ln.cur { background: var(--chip); box-shadow: inset 3px 0 0 var(--laser); }
.code .tk { color: var(--ink); font-weight: 700; }

@media (max-width: 520px) {
  .seg button, .seg label, .seg select { font-size: 11.5px; padding: 5px 7px; white-space: nowrap; }
  .brand h1 { font-size: 23px; }
  .btn { font-size: min(13px, 3.4vw); }
}

/* send dialog */
dialog.send { border: 1px solid var(--ink); background: var(--panel); }
dialog.send h2 { font: 500 24px/1.15 var(--f-display); }
dialog.send input[type="text"], dialog.send input[type="password"] { border: 1px solid var(--ink); background: var(--panel); }
dialog.send .status, dialog.send .status.ok, dialog.send .status.bad, dialog.send .status.warn { background: var(--chip); color: var(--ink); border: 1px solid var(--ink); }
dialog.send .status.bad { box-shadow: inset 4px 0 0 var(--laser); }
dialog.send .status.warn { background: var(--warning); color: #262422; }
dialog.send .prog i { background: var(--ink); }
dialog.send label.tick input { accent-color: var(--ink); }
"""

SKIN_JS = r"""
// ---- skin: the 3D stage reads its colours from the skin's CSS tokens, and follows the theme ----
const SKIN = { dockFill: [], dockEdge: [] };
function skinCol(name) { const v = cssVar(name) || '#000000'; const m = /^#([0-9a-f]{6})([0-9a-f]{2})?$/i.exec(v); return { c: new THREE.Color(m ? '#' + m[1] : v), a: m && m[2] ? parseInt(m[2], 16) / 255 : 1 }; }
function skinScene() {
  if (!renderer) return;
  const st = skinCol('--stage'); renderer.setClearColor(st.c, 1);
  const set = (mat, name, keepOpacity) => { if (!mat) return; const k = skinCol(name); mat.color.copy(k.c); if (!keepOpacity && k.a < 1) { mat.transparent = true; mat.opacity = k.a; } mat.needsUpdate = true; };
  set(SKIN.plateMat, '--plate'); set(SKIN.gridMat, '--grid'); set(SKIN.edgeMat, '--edge'); set(SKIN.markMat, '--mark');
  SKIN.dockFill.forEach(m => { set(m, '--stage', true); m.opacity = 0.0; });
  SKIN.dockEdge.forEach(m => { set(m, '--dock', true); m.opacity = 0.7; });
  set(SKIN.nozzleMat, '--laser');
  if (pathMat) { pathMat.uniforms.uCurCol.value.copy(skinCol('--laser').c); pathMat.uniforms.uDimCol.value.copy(skinCol('--stage').c); }
  needsRender = true;
}
// lines of items ("name · 10.2 MB · read in 0.3 s") break only at the separators, and a number keeps its unit
function skinItems(el) {
  if (!el || el.dataset.skinText === el.textContent) return;
  const parts = el.textContent.split(' · ');
  el.textContent = '';
  parts.forEach((t, i) => { const sp = document.createElement('span'); sp.style.whiteSpace = 'nowrap'; sp.textContent = t + (i < parts.length - 1 ? '\u00a0·' : ''); el.append(sp); if (i < parts.length - 1) el.append(' '); });
  el.dataset.skinText = el.textContent;
}
document.addEventListener('DOMContentLoaded', () => {
  const fl = document.getElementById('fileLine');
  skinItems(fl);
  new MutationObserver(() => skinItems(fl)).observe(fl, { childList: true, characterData: true, subtree: true });
});
"""

NO_ORPHANS_RUN = r"""(() => {
  let t, busy = false;
  const run = () => {
    busy = true;
    try {
      skinNoOrphans();
      document.querySelectorAll('.legend .li').forEach((li) => {
        const n = [...li.childNodes].reverse().find((c) => c.nodeType === 3 && c.textContent.trim());
        if (n) n.textContent = n.textContent.replace(/ (\S+)\s*$/, '\u00a0$1');
      });
    } finally { setTimeout(() => { busy = false; }, 0); }
  };
  run();
  new MutationObserver(() => { if (busy) return; clearTimeout(t); t = setTimeout(run, 150); })
    .observe(document.getElementById('app'), { childList: true, subtree: true });
})();
"""

SWAPS = [
    # the skill's no-orphans script looks for #app
    ('<div class="app">', '<div class="app" id="app">'),
    # fonts: the design system's faces
    (r'<link rel="stylesheet" href="https://fonts\.googleapis\.com/css2\?family=Archivo[^"]*">',
     '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500;0,600;1,500;1,700&family=IBM+Plex+Mono:wght@400;500;700&display=swap">'),
    ('<title>U1 G-code Viewer</title>', '<title>U1 G-code Viewer</title>\n<meta name="robots" content="noindex">'),
    # stage materials: keep references so the skin can colour them
    ("renderer.setClearColor(0x1b1d20, 1);", "renderer.setClearColor(0xffffff, 1);"),
    ("new THREE.MeshBasicMaterial({ color: 0x3a3227 })", "(SKIN.plateMat = new THREE.MeshBasicMaterial({ color: 0x3a3227 }))"),
    ("new THREE.LineBasicMaterial({ color: 0x5c5040 })", "(SKIN.gridMat = new THREE.LineBasicMaterial({ color: 0x5c5040 }))"),
    ("new THREE.LineBasicMaterial({ color: 0x3a3d42 })", "(SKIN.edgeMat = new THREE.LineBasicMaterial({ color: 0x3a3d42 }))"),
    ("new THREE.MeshBasicMaterial({ color: 0xa47b3a })", "(SKIN.markMat = new THREE.MeshBasicMaterial({ color: 0xa47b3a }))"),
    ("new THREE.MeshBasicMaterial({ color: 0x9aa0a8, transparent: true, opacity: 0.14, depthWrite: false })",
     "(m => (SKIN.dockFill.push(m), m))(new THREE.MeshBasicMaterial({ color: 0x9aa0a8, transparent: true, opacity: 0.14, depthWrite: false }))"),
    ("new THREE.LineBasicMaterial({ color: 0x9aa0a8, transparent: true, opacity: 0.55 })",
     "(m => (SKIN.dockEdge.push(m), m))(new THREE.LineBasicMaterial({ color: 0x9aa0a8, transparent: true, opacity: 0.55 }))"),
    ("new THREE.MeshBasicMaterial({ color: 0xffe9b0 })", "(SKIN.nozzleMat = new THREE.MeshBasicMaterial({ color: 0xffe9b0 }))"),
    ("  resize();\n  animate();", "  resize();\n  skinScene();\n  animate();"),
    # the current move in the laser's red; "dim lower" fades toward the stage ground
    ("uniform int uMode; uniform float uTravel; uniform float uDim;", "uniform int uMode; uniform float uTravel; uniform float uDim; uniform vec3 uCurCol; uniform vec3 uDimCol;"),
    ("c = mix(c, vec3(.32,.33,.35), .62);", "c = mix(c, uDimCol, .62);"),
    ("if (id == uCur) c = vec3(1., .93, .55);", "if (id == uCur) c = uCurCol;"),
    ("uTravel: { value: state.travel ? 1 : 0 }, uDim: { value: state.dim ? 1 : 0 },",
     "uTravel: { value: state.travel ? 1 : 0 }, uDim: { value: state.dim ? 1 : 0 }, uCurCol: { value: skinCol('--laser').c }, uDimCol: { value: skinCol('--stage').c },"),
    ("const reTheme = () => { drawHist(); drawLayerChart(); };", "const reTheme = () => { drawHist(); drawLayerChart(); skinScene(); };"),
    # the time split: extruding in ink, travel muted, swaps in birch, other ruled
    ("background:var(--accent)\"></i><i style=\"width:${100 * trav / tot}%;background:var(--muted)\"></i><i style=\"width:${100 * swapT / tot}%;background:var(--note)\"></i><i style=\"width:${100 * other / tot}%;background:var(--line)\"></i>",
     "background:var(--ink)\"></i><i style=\"width:${100 * trav / tot}%;background:var(--muted)\"></i><i style=\"width:${100 * swapT / tot}%;background:var(--hatch)\"></i><i style=\"width:${100 * other / tot}%;background:var(--chip)\"></i>"),
    ("<i style=\"background:var(--note)\"></i>Swaps", "<i style=\"background:var(--hatch)\"></i>Swaps"),
    ("<i style=\"background:var(--line)\"></i>Other", "<i style=\"background:var(--chip);outline:1px solid var(--ink)\"></i>Other"),
]


def build():
    s = open(SRC, encoding="utf-8").read()
    for old, new in SWAPS:
        if old.startswith('<link rel="stylesheet" href="https://fonts\\.googleapis'):
            n = len(re.findall(old, s))
            assert n == 1, f"font link found {n} times"
            s = re.sub(old, new, s)
            continue
        n = s.count(old)
        assert n == 1, f"expected one match, found {n}: {old[:70]}"
        s = s.replace(old, new)
    # the skin stylesheet goes after the page's own, so it wins on equal specificity
    i = s.index("</style>\n</head>")
    s = s[:i] + SKIN_CSS + s[i:]
    # the skin's stage code goes before initGL, which uses it
    j = s.index("function initGL() {")
    s = s[:j] + SKIN_JS.lstrip() + "\n" + s[j:]
    # no orphans: the skill's script, run again whenever the viewer redraws a panel, plus the legend's buttons
    k = s.rindex("</body>")
    s = s[:k] + "<script>\nfunction skinNoOrphans() {\n" + open(NO_ORPHANS, encoding="utf-8").read() + "\n}\n" + NO_ORPHANS_RUN + "</script>\n" + s[k:]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(s)
    print(f"wrote {os.path.relpath(OUT, ROOT)} ({len(s) // 1024} KB, {len(SWAPS)} swaps)")


if __name__ == "__main__":
    build()
