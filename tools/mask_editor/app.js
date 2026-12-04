import { initViewer } from './viewer.js';
import { createI18n, bindToggle } from './i18n.js';
import { EDITOR_DICT, EDITOR_PATTERNS } from './i18n_en.js';
import { SERVER_DICT, SERVER_PATTERNS } from './i18n_server_en.js';
import { renderThumb } from './thumbs.js';
import { ATLAS, LAYER_STYLE, buildBoxes, boxAt, gridHasMask, bresenham, brushCells, texelAt, drawAtlas,
         paintLuma, paintColor } from './atlas.js';
import { pickValue, rememberValue, resolveMaskTarget, nextHairLength, readHairFace, writeHairScope, forkHairFace,
         nextLayer3d, layer3dMeshes, strokeValueForButton, baseTone,
         PAINT_SHADES, clampPaintShade, paintCellWrites, paintLayersOf, migratePaint, paintIsRendered, STYLE_CATEGORIES, styleCatKeys,
         // The pixel editor's helpers. They went missing from this list once and
         // the mode threw ReferenceError on every stroke, so the brush looked
         // dead while the mask editor kept working.
         OVERLAY_SIZE, emptyOverlayGrid, hexToRgb, rgbToHex, overlayCellFor, sameOverlayCell,
         strokeAllowed, targetIsWorn } from './selection.js';
import {
  ATTR_LABELS as JOB_ATTR_LABELS, ATTR_TEXT as JOB_ATTR_TEXT, ATTR_GROUPS as JOB_ATTR_GROUPS,
  ATTR_FIELDS as JOB_ATTR_FIELDS, HAT_DEFAULT, attrText, hairWarning as jobHairWarning, visibleValues,
  buildAttributesPanel,
} from './panel.js';

const $ = (s) => document.querySelector(s);

// All editor requests go through here. When the server has an access token
// configured, a 401 asks once for the token, stores it as a cookie, and retries.
// Job mode: this page is the per-skin editor on the website. The developer
// endpoints map onto the owner's job API; there is no token or photo step.
const JOB = window.MASK_EDITOR_JOB || null;
// English locale (2026-12-04): the page is translated where it is shown; see
// i18n.js. Started before boot so the first paint is already in the language.
const I18N = createI18n({
  dict: { ...SERVER_DICT, ...EDITOR_DICT },
  patterns: [...SERVER_PATTERNS, ...EDITOR_PATTERNS],
});
I18N.start();
window.maskEditorI18n = I18N;
// Declared up here: a const read before its line throws (TDZ) and would
// abort boot() - the blank-editor trap.
// Mouse or touch wording (owner request, 2026-12-03): phones have no click,
// right button or wheel.
const IS_TOUCH = (window.matchMedia && window.matchMedia('(pointer: coarse)').matches)
  || ('ontouchstart' in window && navigator.maxTouchPoints > 0);
document.body.dataset.input = IS_TOUCH ? 'touch' : 'mouse';

const JOB_INDEX = Number(window.MASK_EDITOR_INDEX || 1) || 1;
const JOB_API = JOB ? `/api/v1/jobs/${JOB}` : null;

async function jobFetch(url, opts = {}) {
  const path = url.split('?')[0];
  const query = url.includes('?') ? url.slice(url.indexOf('?') + 1) : '';
  const send = (u, o = {}) => fetch(u, { cache: 'no-store', credentials: 'same-origin', ...o });
  if (path === '/api/defaults') return send(`${JOB_API}/editor?index=${JOB_INDEX}`);
  if (path === '/api/seed-all') return send(`${JOB_API}/editor?index=${JOB_INDEX}&baseline=1`);
  if (path === '/api/seed') return send(`${JOB_API}/seed?index=${JOB_INDEX}&${query}`);
  if (path === '/api/preview') return send(`${JOB_API}/preview`, opts);
  if (path === '/api/save') return send(`${JOB_API}/overlay`, { ...opts, method: 'PUT' });
  if (path === '/api/photo') return new Response('null', { headers: { 'Content-Type': 'application/json' } });
  return send(url, opts);
}

async function apiFetch(url, opts = {}) {
  if (JOB) return jobFetch(url, opts);
  // same-origin so the auth cookie set by /api/auth is actually sent.
  const send = () => fetch(url, { cache: 'no-store', credentials: 'same-origin', ...opts });
  const r = await send();
  if (r.status !== 401) return r;
  // Normally the page route already set the cookie, so this only fires when the
  // server runs without a token file or the cookie was rejected.
  if (typeof state !== 'undefined') {
    state.notice = '로그인이 필요합니다 — 토큰을 입력하거나 새로고침 해주세요.';
    updateStatus();
  }
  const token = window.prompt(I18N.t('편집기 접근 토큰 (서버의 out/mask_editor/access_token 값)'));
  if (!token) return r;
  const auth = await fetch('/api/auth', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }),
  });
  if (!auth.ok) {
    if (typeof state !== 'undefined') { state.notice = '토큰이 맞지 않아요'; updateStatus(); }
    return r;
  }
  return send();
}
const dimsFor = (face) => (state.dims && state.dims[face]) || [8, 8];
const BRUSH_STORAGE = 'skinmaker.brush.v1';
const BRUSH_SIZES = [1, 2, 4];
// Brush size survives reloads; anything unexpected falls back to 1px.
function loadBrush() {
  try {
    const n = Number(localStorage.getItem(BRUSH_STORAGE));
    return BRUSH_SIZES.includes(n) ? n : 1;
  } catch {
    return 1;
  }
}
const state = {
  faces: null, dims: null, layers: null, maskable: null, masks: null,
  enums: null, defaults: null, models: null, combo: null, comboKeys: [], model: 'classic', defaultsCombo: null,
  effective: null, warnings: [], notice: '',
  boxes: [], atlasRects: null, slimRects: null, slimSubFaces: [], key: null, value: null, layer: 'L1', face: null,
  mode: 'paint', viewMode: 'final', source: 'draft', mirror: false,
  // Which layer the 3D view paints and shows. Kept apart from state.layer (the
  // 2D atlas selection) so switching one does not silently move the other.
  layer3d: 'L2',
  // Direct-pixel mode: brush writes brightness into entry.paint instead of the
  // 0/1 mask, so the drawing becomes that mask's artwork.
  pixelMode: false,
  // maskTargetId() whose 3D tint the user dismissed by editing (null = shown).
  tintDismissed: null,
  paintShade: 100,
  // 'mask' = the mask editor, 'pixel' = the full-colour drawing editor. One page,
  // two tool sets; the mode only changes what a stroke writes and which groups
  // are visible. The per-skin editor opens on the pixel editor (owner request,
  // 2026-12-03); the developer mask editor keeps opening on masks.
  editorMode: JOB ? 'pixel' : 'mask',
  // Shift held on the eyedropper click: take that one texel, not the face tone.
  pickExact: false,
  pixelColor: '#2ec27e',
  // Tool of the 3D viewer: hand (orbit) / paint / erase / eyedropper. The hand
  // is the default in both editors (owner request, 2026-12-03).
  pixelTool: 'hand',
  // Tool of the atlas: hand (pan / zoom) / paint / erase. Default hand.
  atlasTool: 'hand',
  eyedropper: false,
  // Preview the drawing with the photo's garment colour instead of greyscale.
  // Shading previews in the photo's garment colour by default (owner request
  // 2026-12-04); the checkbox turns it back to greyscale.
  paintRealColor: true,
  photoColors: null,
  brush: loadBrush(),
  zoom: 8, hover: null,
  lastValue: {}, hairLength: null, lengthOnly: true,
  painting: false, painting3d: false, stroke: 0, last: null, baseImg: null, underImg: null, underTarget: null,
  history: { undo: [], redo: [] }, showBase: true,
  dirty: false, saving: false, savePromise: null, savedRevision: null, autosaveTimer: null,
  jobCandidates: [], jobOverrideNames: [], jobHistory: [],
};
let viewer = null;
const COMBO_STORAGE = 'skinmaker.combo.v1';
const COMBO_PRESETS = [
  { label: 'hoodie · long', combo: { top_garment: 'hoodie', sleeve_len: 'long', hood: 'down',
    hair_style: 'long_wavy', hair_length: 'long', bottom_garment: 'jeans' } },
  { label: 'jacket · short', combo: { top_garment: 'jacket', inner_top: 'shirt', closure_type: 'open',
    collar_type: 'shirt', sleeve_len: 'long', hair_style: 'short', hair_length: 'short',
    bottom_garment: 'pants' } },
  { label: 'dress · very long', combo: { top_garment: 'dress', sleeve_len: 'none', bottom_garment: 'none',
    hair_style: 'long_straight', hair_length: 'very_long' } },
  { label: 'tee · bob', combo: { top_garment: 'tee', sleeve_len: 'short', bottom_garment: 'jeans',
    hair_style: 'bob', hair_length: 'medium' } },
];

const maskName = () => `${state.key}.${state.value}`;
// The skin editor opens with NO mask selected (it used to start on hood.up, so a
// first stroke silently edited the hood). Every paint path checks this first.
const hasTarget = () => !!(state.key && state.value);
const NO_TARGET_NOTICE = '편집할 마스크를 먼저 고르세요 — 속성 패널의 "마스크" 버튼';

// A hair_style entry nests one grid set per length (``entry.lengths[name]``).
// Everything that touches grids goes through this scope, so painting edits the
// selected length instead of the shared head silhouette.
const HAIR_KEY = 'hair_style';
function hairLengthsOf(name) {
  const entry = state.masks?.[name];
  const nested = entry && entry.lengths;
  return nested && typeof nested === 'object' ? Object.keys(nested) : [];
}
function gridScope(name, layer) {
  const entry = state.masks?.[name];
  if (!entry) return null;
  if (state.key === HAIR_KEY && state.hairLength && entry.lengths) {
    const per = entry.lengths[state.hairLength];
    if (per) return per;
  }
  return entry;
}
const curMask = () => ensureMask();
const gridFor = (face, layer = state.layer) => curMask()[layer][face];

function blank(face) { const [w, h] = dimsFor(face); return Array.from({ length: h }, () => Array(w).fill(0)); }

function ensureMask() {
  if (!state.masks[state.key + '.' + state.value]) {
    state.masks[state.key + '.' + state.value] = { L1: {}, L2: {} };
  }
  const m = state.masks[state.key + '.' + state.value];
  for (const layer of state.layers) {
    if (!m[layer]) m[layer] = {};
    for (const face of state.faces) {
      if (!m[layer][face]) m[layer][face] = blank(face);
    }
  }
  return m;
}

function defaultCombo() {
  return { ...(state.defaultsCombo || {}) };
}

function sanitizeCombo(raw) {
  const combo = defaultCombo();
  for (const key of state.comboKeys) {
    const value = raw && raw[key];
    if (state.enums && state.enums[key] && state.enums[key].includes(value)) combo[key] = value;
  }
  return combo;
}

function loadCombo() {
  let model = 'classic';
  try {
    const hash = new URLSearchParams(location.hash.replace(/^#/, ''));
    if (hash.get('v') === '1') {
      const raw = Object.fromEntries(state.comboKeys.map((key) => [key, hash.get(key)]));
      const m = hash.get('model');
      if (state.models && state.models.includes(m)) model = m;
      return { combo: sanitizeCombo(raw), model };
    }
  } catch {}
  try {
    const raw = JSON.parse(localStorage.getItem(COMBO_STORAGE) || 'null');
    if (raw && raw.v === 1) {
      if (state.models && state.models.includes(raw.model)) model = raw.model;
      return { combo: sanitizeCombo(raw.combo || {}), model };
    }
  } catch {}
  return { combo: defaultCombo(), model };
}

function saveCombo() {
  if (JOB) return;
  if (!state.combo) return;
  const params = new URLSearchParams({ v: '1', model: state.model });
  for (const key of state.comboKeys) params.set(key, state.combo[key]);
  try { history.replaceState(null, '', '#' + params.toString()); } catch {}
  try {
    localStorage.setItem(COMBO_STORAGE, JSON.stringify({ v: 1, model: state.model, combo: state.combo }));
  } catch {}
}

function syncComboUI() {
  for (const sel of document.querySelectorAll('#comboGrid select[data-combo]')) {
    if (state.combo) sel.value = state.combo[sel.dataset.combo];
  }
  const model = document.querySelector('#comboModel');
  if (model) model.value = state.model;
  const status = document.querySelector('#comboStatus');
  if (status) status.textContent = `3D: ${state.model}` +
    (state.combo && state.combo.symmetry === 'asymmetric' ? ' · symmetry: metadata (no visual)' : '');
}

function setCombo(key, value) {
  if (!state.combo || !state.enums[key] || !state.enums[key].includes(value)) return;
  state.combo[key] = value;
  saveCombo(); syncComboUI();
  // Changing hair_length from the attribute panel must move the "수정 중"
  // selector too, and the selector must write back the other way.
  if (key === 'hair_length') { syncHairLength(); renderMaskTarget(); }
  schedulePreview();
}

function renderCombo() {
  const grid = document.querySelector('#comboGrid');
  if (!grid) return;
  grid.innerHTML = '';
  for (const key of state.comboKeys) {
    const item = document.createElement('label');
    item.className = 'comboItem';
    const name = document.createElement('span');
    name.textContent = key;
    const sel = document.createElement('select');
    sel.dataset.combo = key;
    for (const value of state.enums[key]) {
      const option = document.createElement('option');
      option.value = value; option.textContent = value;
      sel.append(option);
    }
    sel.onchange = () => setCombo(key, sel.value);
    item.append(name, sel);
    grid.append(item);
  }
  const model = document.querySelector('#comboModel');
  if (model) {
    model.innerHTML = '';
    for (const m of (state.models || ['classic'])) {
      const option = document.createElement('option');
      option.value = m; option.textContent = m;
      model.append(option);
    }
    model.onchange = () => {
      state.model = model.value;
      setModelView(state.model);
      if (viewer) viewer.setModel(state.model);
      saveCombo(); syncComboUI(); schedulePreview();
    };
  }
  const presets = document.querySelector('#comboPresets');
  if (presets) {
    presets.innerHTML = '';
    for (const preset of COMBO_PRESETS) {
      const button = document.createElement('button');
      button.textContent = preset.label;
      button.onclick = () => {
        state.combo = { ...defaultCombo(), ...preset.combo };
        saveCombo(); syncComboUI(); schedulePreview();
      };
      presets.append(button);
    }
  }
  const reset = document.querySelector('#comboReset');
  if (reset) reset.onclick = () => {
    state.combo = defaultCombo();
    state.model = 'classic';
    setModelView(state.model);
    if (viewer) viewer.setModel(state.model);
    saveCombo(); syncComboUI(); schedulePreview();
  };
  syncComboUI();
}


// ---- 2D atlas (canvas) -------------------------------------------------

const ZOOM_MIN = 2;
const ZOOM_MAX = 24;
const WHEEL_STEP = 40;          // accumulated deltaY per zoom step (trackpads send many small deltas)
const STROKE_THROTTLE_MS = 150;
const SCHEDULE_DEBOUNCE_MS = 200;
const HISTORY_MAX = 100;
let atlasCanvas = null;
let atlasCtx = null;
let drawQueued = false;
let overlayCanvas = null;
let overlayCtx = null;
let wheelAccum = 0;

function activeBox() {
  return state.boxes.find((b) => b.face === state.face && b.layer === state.layer) || null;
}

// Read grid for a box: the slim override when the box is a slim sub-face and
// one exists, else the classic grid (its extra columns are ignored by the box).
function readGrid(name, layer, face, sub, masks = state.masks) {
  const entry = masks?.[name];
  if (!entry) return null;
  if (sub === 'slim' && entry.slim?.[layer]?.[face]) return entry.slim[layer][face];
  // A hair face lives either in the per-length set (nape, body drape) or in the
  // entry's shared grid (the head silhouette). Read exactly like the renderer
  // does, or the atlas shows nothing for the shared head faces and the first
  // click replaces the silhouette with an empty per-length grid.
  if (state.key === HAIR_KEY && state.hairLength) {
    return readHairFace(entry, state.hairLength, layer, face);
  }
  return entry[layer]?.[face] || null;
}

// No L1 -> L2 fallback. It showed the L1 drawing inside the L2 box, so painting
// L1 looked like it had also painted L2 - the user never touched that grid and
// could not clear it. Each layer shows only its own grid.
function displayGrid(name, layer, face, sub) {
  return readGrid(name, layer, face, sub);
}

// --- pixel editor: a full-colour 64x64 layer ---------------------------------

function overlayGrid() {
  if (!state.masks.overlay) state.masks.overlay = { grid: null };
  const o = state.masks.overlay;
  if (!Array.isArray(o.grid)) o.grid = emptyOverlayGrid(OVERLAY_SIZE);
  return o.grid;
}

function overlayAt(x, y) {
  const o = state.masks.overlay;
  const row = o && Array.isArray(o.grid) && o.grid[y];
  return row ? row[x] : null;
}

// One texel of the drawing layer. `value` is 0 for erase, 1 to paint the picked
// colour. Returns whether anything changed, like the mask paths.
function paintOverlay(x, y, value) {
  if (x < 0 || y < 0 || x >= OVERLAY_SIZE || y >= OVERLAY_SIZE) return false;
  const grid = overlayGrid();
  // The stroke value says paint (1) or erase (0); the atlas and the 3D view
  // have separate tools now, so the 3D tool must not decide an atlas stroke.
  const cell = overlayCellFor('paint', state.pixelColor, value);
  const from = grid[y][x];
  if (sameOverlayCell(from, cell)) return false;
  grid[y][x] = cell;
  if (txn) txn.push({ overlay: true, x, y, from, to: cell });
  return true;
}

// Pick the colour the user can SEE at this atlas cell.
//
// The drawing sits on top of the rendered skin, so a painted cell must win; below
// it is the server render, which is what makes sampling the original skin work at
// all (the overlay alone only knew about painted cells).
// RGBA of the last server render, read once per image.
let basePixels = null;
let basePixelsOf = null;
function baseImageData() {
  if (!state.baseImg) return null;
  if (basePixelsOf !== state.baseImg) {
    const c = document.createElement('canvas');
    c.width = c.height = OVERLAY_SIZE;
    const ctx = c.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(state.baseImg, 0, 0, OVERLAY_SIZE, OVERLAY_SIZE);
    basePixels = ctx.getImageData(0, 0, OVERLAY_SIZE, OVERLAY_SIZE).data;
    basePixelsOf = state.baseImg;
  }
  return basePixels;
}

// Colour of the skin at an atlas texel: a hand-drawn pixel as drawn, otherwise
// the render's main tone of that colour on the same face (see baseTone), or the
// exact texel with Shift. Returns null on a transparent texel.
function sampleColor(x, y, exact = state.pickExact) {
  if (x < 0 || y < 0 || x >= OVERLAY_SIZE || y >= OVERLAY_SIZE) return null;
  const drawn = overlayAt(x, y);
  if (drawn && drawn[3]) return [drawn[0], drawn[1], drawn[2]];
  const data = baseImageData();
  if (!data) return null;
  const at = (px, py) => { const i = (py * OVERLAY_SIZE + px) * 4; return [data[i], data[i + 1], data[i + 2], data[i + 3]]; };
  const [r, g, b, a] = at(x, y);
  if (!a) return null;
  const box = exact ? null : boxAt(state.boxes, x, y);
  if (!box) return [r, g, b];
  const face = [];
  for (let v = 0; v < box.h; v++) {
    for (let u = 0; u < box.w; u++) {
      const p = at(box.x + u, box.y + v);
      if (p[3] && !(overlayAt(box.x + u, box.y + v) || [])[3]) face.push(p);
    }
  }
  return baseTone([r, g, b], face);
}

function pickOverlayColor(x, y) {
  const rgb = sampleColor(x, y);
  if (!rgb) return false;
  state.pixelColor = rgbToHex(rgb);
  const input = $('#pixelColor');
  if (input) input.value = state.pixelColor;
  return true;
}

// Hand-painted brightness at a cell (0 = not painted). The atlas shows it as
// greyscale, so the same helper feeds both the mask and the paint display.
// The photo's garment colour, used only by the "실제 색 미리보기" toggle. The
// asset stores brightness alone, so this is a preview of what the render will do.
function garmentColor() {
  if (!state.paintRealColor) return null;   // greyscale is the default preview
  // A bottom garment's shading takes the bottom colour, like the renderer.
  const c = state.photoColors && (state.key === 'bottom_garment' ? state.photoColors.bottom : state.photoColors.top);
  return Array.isArray(c) ? c : null;
}

// Paint is per layer: an L1 shade must never show in the L2 box (or vice versa).
function paintAt(box, u, v) {
  const entry = state.masks[maskName()];
  const layers = entry ? paintLayersOf(entry) : {};
  const grid = layers[box.layer] && layers[box.layer][box.face];
  if (!grid || !grid[v]) return 0;
  return grid[v][u] || 0;
}

function cellOn(box, u, v) {
  const grid = readGrid(maskName(), box.layer, box.face, box.sub);
  return !!(grid && grid[v] && grid[v][u]);
}

function hasMaskFor(box) {
  for (let v = 0; v < box.h; v++) for (let u = 0; u < box.w; u++) if (cellOn(box, u, v)) return true;
  return false;
}

// Switch the atlas between the classic and slim layouts.
function setModelView(model) {
  const slim = model === 'slim';
  state.boxes = buildBoxes(slim ? state.slimRects : state.atlasRects, slim ? state.slimSubFaces : null);
  if (!state.boxes.some((b) => b.face === state.face && b.layer === state.layer)) {
    const first = state.boxes.find((b) => b.layer === 'L1' && b.face === 'head.front') || state.boxes[0];
    state.layer = first.layer;
    state.face = first.face;
  }
  scheduleDraw(); updateStatus();
}

function scheduleDraw() {
  if (drawQueued) return;
  drawQueued = true;
  requestAnimationFrame(() => { drawQueued = false; drawAtlasNow(); });
}

function drawAtlasNow() {
  if (!atlasCtx) return;
  const z = state.zoom;
  const size = ATLAS * z;
  if (atlasCanvas.width !== size) {
    atlasCanvas.width = size;
    atlasCanvas.height = size;
    atlasCanvas.style.width = `${size}px`;
    atlasCanvas.style.height = `${size}px`;
  }
  atlasCtx.imageSmoothingEnabled = false;
  drawAtlas(atlasCtx, {
    boxes: state.boxes, zoom: z, cellOn, hasMaskFor, paintAt, garmentAt: garmentColor, overlayAt,
    activeBox: activeBox(), hover: state.hover, brush: state.brush,
    base: state.showBase && state.baseImg ? state.baseImg : null,
  });
  const zl = document.querySelector('#zoomLabel');
  if (zl) zl.textContent = `${z}×`;
}

// Zoom keeps the texel under the cursor fixed on screen (anchor = client point).
function setZoom(z, anchor = null) {
  const next = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, Math.round(z)));
  if (next === state.zoom) return;
  const wrap = document.querySelector('#atlasWrap');
  let fx = null, fy = null;
  if (anchor && atlasCanvas) {
    const before = atlasCanvas.getBoundingClientRect();
    fx = (anchor.clientX - before.left) / state.zoom;
    fy = (anchor.clientY - before.top) / state.zoom;
  }
  state.zoom = next;
  drawAtlasNow();
  if (fx !== null && wrap) {
    const after = atlasCanvas.getBoundingClientRect();
    wrap.scrollLeft += (after.left + fx * next) - anchor.clientX;
    wrap.scrollTop += (after.top + fy * next) - anchor.clientY;
  }
}

function fitZoom() {
  const wrap = document.querySelector('#atlasWrap');
  const width = wrap ? wrap.clientWidth - 16 : ATLAS * 8;
  setZoom(Math.floor(width / ATLAS));
}

function updateStatus() {
  const cell = $('#status');
  if (!cell) return;
  const box = activeBox();
  let where = box ? `${box.layer} · ${box.face}` : '—';
  if (state.hover && box) {
    where += ` · (${state.hover.u - box.x}, ${state.hover.v - box.y})`;
  } else if (state.hover) {
    where += ` · atlas (${state.hover.u}, ${state.hover.v})`;
  }
  const notice = state.notice ? ` · ${state.notice}` : '';
  cell.textContent = `${hasTarget() ? maskName() : '마스크 선택 없음'} · ${where} — ${{ hand: '손', paint: '칠하기', erase: '지우개' }[state.atlasTool] || '칠하기'} · ${state.brush}px${IS_TOUCH ? '' : ' (우클릭·Shift = 지우개)'} · model=${state.model}${notice}`;
  syncNapeHint();
}

// Hair masks are only read on the head and the body: the atlas shows arm and leg
// faces, and painting a hair key there renders nothing at all. That is the only
// remaining warning — the nape (head.bottom) is an ordinary per-length face now,
// so the old "hair_length owns the nape" banner became wrong: it told the user
// their paint was discarded while the renderer was applying it, and its switch
// button pointed at a key that no longer exists (setKey('hair_length') left
// state.value undefined and cleared the selection).
// Parts whose hair masks the renderer reads: head, body, and the arms
// (a strand over the shoulder). Legs are still ignored.
const HAIR_PARTS = ['head.', 'body.', 'r_arm.', 'l_arm.'];

function syncNapeHint() {
  // The banner also reports the selected face/layer, so refresh it here: every
  // place that changes face or key/value already calls this.
  renderMaskTarget();
  const box = $('#napeHint');
  if (!box) return;
  const text = $('#napeHintText');
  const btn = $('#napeSwitchBtn');
  const onHair = String(state.key || '').startsWith('hair_');
  const unreadFace = onHair && !HAIR_PARTS.some((p) => String(state.face || '').startsWith(p));
  box.hidden = !unreadFace;
  if (btn) btn.hidden = true;
  if (!unreadFace) return;
  if (text) {
    text.textContent = '머리카락 마스크는 head·body·팔에만 반영돼요. '
      + `${state.face}에 칠한 값은 렌더에 반영되지 않아요.`;
  }
}

// ---- history ---------------------------------------------------------------
// A command is either a set of cell changes (strokes, fill, clear) or a whole
// mask snapshot (seed and reset). Cell changes are small; snapshots are rare.

let txn = null;

function txnBegin() { if (!txn) txn = []; }

function txnCommit() {
  if (txn && txn.length) pushCommand({ type: 'cells', changes: txn });
  txn = null;
}

function pushCommand(cmd) {
  state.history.undo.push(cmd);
  if (state.history.undo.length > HISTORY_MAX) state.history.undo.shift();
  state.history.redo = [];
  markDirty(cmd);
  historyChanged();
}

function applyCommand(cmd, forward) {
  if (cmd.type === 'snapshot') {
    state.masks = JSON.parse(forward ? cmd.after : cmd.before);
    return;
  }
  const list = forward ? cmd.changes : [...cmd.changes].reverse();
  for (const c of list) {
    if (c.overlay) {
      // A pixel-editor cell (paintOverlay). This branch was missing: undo/redo
      // of a pixel stroke fell through to the mask path, changed nothing on the
      // model, and wrote a junk `undefined` mask entry that made the next save
      // fail validation (2026-12-03).
      overlayGrid()[c.y][c.x] = forward ? c.to : c.from;
      continue;
    }
    if (c.paint) {
      // A paint entry restores the brightness grid of its own layer, never the
      // 0/1 mask (the mask bit has its own entry from setCell).
      if (!state.masks[c.name]) state.masks[c.name] = { L1: {}, L2: {} };
      const entry = migratePaint(state.masks[c.name]);
      if (!entry.paint) entry.paint = {};
      if (!entry.paint[c.layer]) entry.paint[c.layer] = {};
      const pg = entry.paint[c.layer][c.face]
        || (entry.paint[c.layer][c.face] = Array.from({ length: c.h }, () => Array(c.w).fill(0)));
      if (!pg[c.v]) pg[c.v] = Array(c.w).fill(0);
      pg[c.v][c.u] = forward ? c.to : c.from;
      continue;
    }
    const entry = state.masks[c.name];
    let grid;
    if (entry && c.scope && c.key === HAIR_KEY) {
      // Write back to the container the cell came from, not whatever the
      // selector points at now.
      if (c.scope === 'shared') {
        if (!entry[c.layer]) entry[c.layer] = {};
        grid = entry[c.layer][c.face] || (entry[c.layer][c.face] = blank(c.face));
      } else {
        grid = forkHairFace(entry, c.hairLength, c.layer, c.face, () => blank(c.face));
      }
    } else {
      grid = ensureGrid(c.name, c.layer, c.face, c.sub, { w: c.w, h: c.h });
    }
    if (grid && grid[c.v]) grid[c.v][c.u] = forward ? c.to : c.from;
  }
}

function undo() {
  const cmd = state.history.undo.pop();
  if (!cmd) return;
  applyCommand(cmd, false);
  state.history.redo.push(cmd);
  markDirty(cmd);
  historyChanged();
}

function redo() {
  const cmd = state.history.redo.pop();
  if (!cmd) return;
  applyCommand(cmd, true);
  state.history.undo.push(cmd);
  markDirty(cmd);
  historyChanged();
}

function historyChanged() {
  const undoBtn = $('#undoBtn');
  const redoBtn = $('#redoBtn');
  undoBtn.disabled = !state.history.undo.length;
  redoBtn.disabled = !state.history.redo.length;
  // Icon buttons over the viewer: the glyph stays, the depth goes in the tooltip
  // (text would replace the curved arrow and undo the compact look).
  undoBtn.textContent = '↶';
  redoBtn.textContent = '↷';
  undoBtn.title = state.history.undo.length
    ? `실행 취소 (${state.history.undo.length}) — Ctrl+Z` : '실행 취소 — Ctrl+Z';
  redoBtn.title = state.history.redo.length
    ? `다시 실행 (${state.history.redo.length}) — Ctrl+Y` : '다시 실행 — Ctrl+Y';
  // The atlas pair mirrors the viewer pair (one history).
  const aUndo = $('#atlasUndoBtn');
  const aRedo = $('#atlasRedoBtn');
  if (aUndo) { aUndo.disabled = undoBtn.disabled; aUndo.title = undoBtn.title; }
  if (aRedo) { aRedo.disabled = redoBtn.disabled; aRedo.title = redoBtn.title; }
  scheduleDraw(); overlayPreview(); schedulePreview(0); updateStatus();
}

// Whole-mask change as one undoable command.
function snapshotChange(nextMasks, label) {
  const before = JSON.stringify(state.masks);
  state.masks = nextMasks;
  const after = JSON.stringify(state.masks);
  if (before !== after) pushCommand({ type: 'snapshot', before, after, label });
  else historyChanged();
}

// ---- painting ------------------------------------------------------------

// Grid for (name, layer, face). The slim sub-view creates its override on first
// touch, copied from the classic grid's columns, so the visible cells stay the same.
function ensureGrid(name, layer, face, sub = null, box = null) {
  if (!state.masks[name]) state.masks[name] = { L1: {}, L2: {} };
  const entry = state.masks[name];
  if (sub === 'slim') {
    if (!entry.slim) entry.slim = { L1: {}, L2: {} };
    if (!entry.slim[layer]) entry.slim[layer] = {};
    if (!entry.slim[layer][face]) {
      const base = readGrid(name, layer, face, null);
      const w = box ? box.w : 3;
      const h = box ? box.h : (base ? base.length : 12);
      entry.slim[layer][face] = Array.from({ length: h }, (_, v) =>
        Array.from({ length: w }, (_, u) => (base && base[v] && base[v][u] ? 1 : 0)));
    }
    return entry.slim[layer][face];
  }
  // Write where the face already lives (see writeHairScope): the shared head
  // silhouette stays shared, the nape and drape stay per-length. Creating an
  // empty per-length grid for a shared face used to erase the hair.
  if (state.key === HAIR_KEY && state.hairLength) {
    if (writeHairScope(entry, state.hairLength, layer, face, state.lengthOnly) === 'shared') {
      if (!entry[layer]) entry[layer] = {};
      if (!entry[layer][face]) entry[layer][face] = blank(face);
      return entry[layer][face];
    }
    return forkHairFace(entry, state.hairLength, layer, face, () => blank(face));
  }
  if (!entry[layer]) entry[layer] = {};
  if (!entry[layer][face]) entry[layer][face] = blank(face);
  return entry[layer][face];
}

// Set one cell of the current mask and record the change for undo.
// Hand-painted brightness grid for the current mask entry. Stored beside the
// layers (`paint`) so a mask stays a pure 0/1 grid.
// Per layer: `entry.paint[layer][face]`. One grid shared by both layers is what
// made painting L1 paint L2 and an L2 edit show up on L1.
function paintGrid(name, layer, face) {
  if (!state.masks[name]) state.masks[name] = { L1: {}, L2: {} };
  const entry = migratePaint(state.masks[name]);
  if (!entry.paint) entry.paint = {};
  if (!entry.paint[layer]) entry.paint[layer] = {};
  if (!entry.paint[layer][face]) {
    const b = state.boxes.find((x) => x.face === face && x.layer === layer) || null;
    const w = b ? b.w : 8;
    const h = b ? b.h : 8;
    entry.paint[layer][face] = Array.from({ length: h }, () => Array(w).fill(0));
  }
  return entry.paint[layer][face];
}

// Write one painted cell. `shade` is a brightness percentage; 0 clears it.
// Painting switches the mask cell on (a pixel cannot float outside the
// silhouette) and erasing switches it off, so one eraser pass removes the cell.
function setPaintCell(box, u, v, shade) {
  if (u < 0 || v < 0 || u >= box.w || v >= box.h) return false;
  // Erasing works on every key: a key without rendered paint still loses the
  // mask cell (and any stale shade), the same as the plain mask eraser.
  if (!paintIsRendered(state.key) && clampPaintShade(shade) > 0) {
    state.notice = '명암은 모자·상의·하의에만 반영돼요 — 이 마스크에는 칠하지 않았어요';
    return false;
  }
  const name = maskName();
  const grid = paintGrid(name, box.layer, box.face);
  if (!grid) return false;
  if (!grid[v]) grid[v] = Array(box.w).fill(0);
  const value = clampPaintShade(shade);
  const from = grid[v][u] || 0;
  // The mask bit goes through setCell so undo records (and restores) it in the
  // container it really lives in. It used to be flipped silently, and the paint
  // entry's undo then wrote the BRIGHTNESS into the 0/1 mask grid.
  const { maskOn } = paintCellWrites(false, value);
  const maskChanged = setCell(box, u, v, maskOn ? 1 : 0);
  if (from === value) return maskChanged;
  grid[v][u] = value;
  if (txn) txn.push({ name, layer: box.layer, face: box.face, w: box.w, h: box.h,
                      u, v, from, to: value, paint: true });
  return true;
}

// Paint a cell and, with mirror on, its twin (same face mirrored, and the paired
// limb). Pixel mode used to skip the mirror entirely.
function setPaintLocal(box, u, v, shade) {
  let changed = setPaintCell(box, u, v, shade);
  if (state.mirror) {
    changed = setPaintCell(box, box.w - 1 - u, v, shade) || changed;
    for (const face of mirroredParts(box)) {
      const twin = state.boxes.find((b) => b.face === face && b.layer === box.layer && b.sub === box.sub);
      if (twin) changed = setPaintCell(twin, twin.w - 1 - u, v, shade) || changed;
    }
  }
  return changed;
}

function setCell(box, u, v, value) {
  if (u < 0 || v < 0 || u >= box.w || v >= box.h) return false;
  const name = maskName();
  const grid = ensureGrid(name, box.layer, box.face, box.sub || null, box);
  const from = grid[v][u];
  if (from === value) return false;
  grid[v][u] = value;
  // Record where the cell actually lives. ensureGrid derives the container from
  // the *current* key/length, so an undo after switching value or length would
  // otherwise write into a different grid and silently do nothing.
  if (txn) txn.push({ name, layer: box.layer, face: box.face, sub: box.sub || null,
                      w: box.w, h: box.h, u, v, from, to: value,
                      scope: (state.key === HAIR_KEY && state.hairLength)
                        ? writeHairScope(state.masks[name], state.hairLength, box.layer, box.face, state.lengthOnly)
                        : null,
                      hairLength: state.hairLength, key: state.key });
  return true;
}

// Paired limb parts. The canvas no longer mirrors automatically, so the mirror
// checkbox has to paint the twin itself; otherwise a strand on r_arm leaves
// l_arm bare.
const MIRROR_PARTS = { 'r_arm': 'l_arm', 'l_arm': 'r_arm', 'r_leg': 'l_leg', 'l_leg': 'r_leg' };

// The paired part's face name, or null when the face has no twin.
function mirroredParts(box) {
  const part = String(box.face || '').split('.', 1)[0];
  const other = MIRROR_PARTS[part];
  return other ? [`${other}.${box.face.split('.').slice(1).join('.')}`] : [];
}

// Set a cell and its mirror (inside the same face, and on the paired limb) when
// mirror is on.
function setLocal(box, u, v, value) {
  let changed = setCell(box, u, v, value);
  if (state.mirror) {
    changed = setCell(box, box.w - 1 - u, v, value) || changed;
    for (const face of mirroredParts(box)) {
      const twin = state.boxes.find((b) => b.face === face && b.layer === box.layer && b.sub === box.sub);
      // The canvas no longer flips u for left parts, so do the flip here: the
      // twin's matching column is the mirrored one.
      if (twin) changed = setCell(twin, twin.w - 1 - u, v, value) || changed;
    }
  }
  return changed;
}

// Paint one atlas texel. The box under the texel decides the layer and face.
// The brush stamps a centered square clipped to that box, so it never spills
// onto the neighbouring face.
function paintTexel(U, V, value) {
  // The pixel editor addresses the atlas directly and ignores masks entirely: it
  // is a full-colour drawing layer that the renderer applies last.
  if (state.editorMode === 'pixel') {
    if (state.eyedropper) {
      if (pickOverlayColor(U, V)) setPixelTool('paint');
      return false;
    }
    return paintOverlay(U, V, value);
  }
  const box = boxAt(state.boxes, U, V);
  if (!box) return false;
  if (!hasTarget()) { state.notice = NO_TARGET_NOTICE; updateStatus(); renderMaskTarget(); return false; }
  state.layer = box.layer;
  state.face = box.face;
  // Sync first: the warning depends on which face is selected, and the user may
  // change key/value before touching the box.
  syncNapeHint();
  let changed = false;
  // Direct-pixel mode: the brush writes artwork (a brightness step) rather than
  // flipping the mask bit. `value === 0` still erases, because the eraser and
  // right-drag must clear the pixel.
  if (state.pixelMode) {
    const shade = value ? state.paintShade : 0;
    for (const [u, v] of brushCells(U - box.x, V - box.y, state.brush, box.w, box.h)) {
      changed = setPaintLocal(box, u, v, shade) || changed;
    }
    if (changed) noteNapePaint();
    return changed;
  }
  for (const [u, v] of brushCells(U - box.x, V - box.y, state.brush, box.w, box.h)) {
    changed = setLocal(box, u, v, value) || changed;
  }
  if (changed) noteNapePaint();
  return changed;
}

// The nape (head.bottom) is a per-length face of hair_style now and IS rendered.
// This used to post "턱은 hair_length 소유 — 렌더에 반영 안 됨", a leftover from the
// removed hair_length key that told the user a working edit was being discarded.
function noteNapePaint() {
  syncNapeHint();
}

// 3D hits are face-local already.
// face/u/v -> absolute atlas column/row (the overlay grid is texture space).
function overlayFromFace(box, u, v) {
  if (!box) return null;
  return [box.x + u, box.y + v];
}

function paintFaceCell(face, layer, u, v, value) {
  const box = state.boxes.find((b) => b.face === face && b.layer === layer);
  if (!box) return false;
  // Pixel mode in 3D writes the overlay, addressed in texture space.
  if (state.editorMode === 'pixel') {
    if (state.eyedropper) {
      const at = overlayFromFace(box, u, v);
      if (at && pickOverlayColor(at[0], at[1])) setPixelTool('paint');
      return false;
    }
    const at = overlayFromFace(box, u, v);
    if (!at) return false;
    const v2 = state.pixelTool === 'erase' ? 0 : value;
    let changed = false;
    for (const [cu, cv] of brushCells(u, v, state.brush, box.w, box.h)) {
      changed = paintOverlay(box.x + cu, box.y + cv, v2) || changed;
    }
    return changed;
  }
  if (!hasTarget()) { state.notice = NO_TARGET_NOTICE; updateStatus(); renderMaskTarget(); return false; }
  state.layer = layer;
  state.face = face;
  syncNapeHint();
  let changed = false;
  // Pixel mode applies in 3D too; it used to flip mask bits here, so a 3D stroke
  // drew silhouette instead of artwork.
  const shade = value ? state.paintShade : 0;
  for (const [cu, cv] of brushCells(u, v, state.brush, box.w, box.h)) {
    changed = (state.pixelMode ? setPaintLocal(box, cu, cv, shade) : setLocal(box, cu, cv, value)) || changed;
  }
  if (changed) noteNapePaint();
  return changed;
}

function beginStroke(U, V, erase) {
  // The pixel editor paints anywhere on the atlas, so the mask-box hit test does
  // not apply there (it was rejecting every stroke: no box under the cursor).
  if (!strokeAllowed(state.editorMode, Boolean(boxAt(state.boxes, U, V)))) return false;
  state.stroke = erase ? 0 : 1;
  if (state.editorMode === 'mask') dismissTint();
  txnBegin();
  state.painting = true;
  state.last = [U, V];
  paintTexel(U, V, state.stroke);
  return true;
}

function extendStroke(U, V) {
  if (!state.painting || !state.last) return;
  const [lu, lv] = state.last;
  for (const [x, y] of bresenham(lu, lv, U, V)) paintTexel(x, y, state.stroke);
  state.last = [U, V];
}

function endStroke() {
  if (!state.painting && !state.painting3d) return;
  state.painting = false;
  state.painting3d = false;
  state.last = null;
  txnCommit();
  historyChanged();
}

// Paint changes: refresh the atlas now, the 3D overlay immediately, and the
// server render throttled while dragging.
function onMaskChanged({ live }) {
  scheduleDraw();
  updateStatus();
  overlayPreview();
  if (live) schedulePreview(STROKE_THROTTLE_MS, true);
  else schedulePreview(SCHEDULE_DEBOUNCE_MS);
}

// ---- instant 3D preview (client overlay on the last server render) --------

// Identity of the edit target; the tint is dismissed per target.
function maskTargetId() {
  return hasTarget() ? `${state.key}|${state.value}|${state.hairLength || ''}` : null;
}

function dismissTint() {
  const id = maskTargetId();
  if (!id || state.tintDismissed === id) return;
  state.tintDismissed = id;
  overlayPreview();
}

// A mask cell that was on in the last render and is off now: show the render
// with that mask cleared there, so an erase is visible before the server answers.
// Needs a split preview for the SAME target (key, value and hair length).
function revealErasedMaskCells() {
  const under = state.underImg;
  const sent = state.underTarget;
  if (!under || !sent || sent.id !== maskTargetId()) return;
  for (const box of state.boxes) {
    for (let v = 0; v < box.h; v++) {
      for (let u = 0; u < box.w; u++) {
        const was = readGrid(sent.name, box.layer, box.face, box.sub, sent.masks);
        if (!(was && was[v] && was[v][u]) || cellOn(box, u, v)) continue;
        const x = box.x + u, y = box.y + v;
        overlayCtx.clearRect(x, y, 1, 1);
        overlayCtx.drawImage(under, x, y, 1, 1, x, y, 1, 1);
      }
    }
  }
}

// Tint the masked texels of the active key/value on the last server render.
// Approximate on purpose: the exact render replaces it when the server answers.
function overlayPreview() {
  // The tint previews the draft on top of the last render; it means nothing
  // against the production asset, so it is off there.
  if (!viewer || state.viewMode !== 'final' || state.source !== 'draft' || !state.baseImg) return;
  if (!overlayCanvas) {
    overlayCanvas = document.createElement('canvas');
    overlayCanvas.width = ATLAS;
    overlayCanvas.height = ATLAS;
    overlayCtx = overlayCanvas.getContext('2d');
  }
  overlayCtx.imageSmoothingEnabled = false;
  overlayCtx.clearRect(0, 0, ATLAS, ATLAS);
  overlayCtx.drawImage(state.baseImg, 0, 0, ATLAS, ATLAS);
  revealErasedMaskCells();
  // The faint tint shows WHERE the picked mask is. Once the user starts editing
  // it (any stroke, a single 3D click included) it only hides the result, so it
  // stays off until another mask is picked.
  // Only a value the skin wears shows its paint/tint (selection.targetIsWorn).
  const worn = hasTarget() && targetIsWorn(currentAttr(state.key), state.value);
  const tint = worn && state.editorMode === 'mask' && state.tintDismissed !== maskTargetId();
  for (const box of state.boxes) {
    if (!worn) break;
    for (let v = 0; v < box.h; v++) {
      for (let u = 0; u < box.w; u++) {
        if (!cellOn(box, u, v)) continue;
        // Painted cells preview as greyscale, matching the atlas: the server
        // render replaces this with the real tinted pixels when it answers.
        const shade = paintAt(box, u, v);
        if (shade) {
          overlayCtx.fillStyle = paintColor(shade, garmentColor());
          overlayCtx.fillRect(box.x + u, box.y + v, 1, 1);
        }
        if (tint) {
          overlayCtx.fillStyle = LAYER_STYLE[box.layer].tint;
          overlayCtx.fillRect(box.x + u, box.y + v, 1, 1);
        }
      }
    }
  }
  // The drawing layer wins over masks in the real render, so stamp it on the
  // preview last here as well.
  for (let y = 0; y < 64; y++) {
    for (let x = 0; x < 64; x++) {
      const cell = overlayAt(x, y);
      if (!cell || !cell[3]) continue;
      overlayCtx.fillStyle = `rgba(${cell[0]}, ${cell[1]}, ${cell[2]}, ${cell[3] / 255})`;
      overlayCtx.fillRect(x, y, 1, 1);
    }
  }
  viewer.setSkinCanvas(overlayCanvas);
}

// ---- server preview --------------------------------------------------------

let previewTimer = null;
let previewSeq = 0;

function schedulePreview(delay = SCHEDULE_DEBOUNCE_MS, throttle = false) {
  if (throttle) {
    if (!previewTimer) previewTimer = setTimeout(() => { previewTimer = null; preview(); }, delay);
    return;
  }
  clearTimeout(previewTimer);
  previewTimer = setTimeout(() => { previewTimer = null; preview(); }, delay);
}

// Cache-bust a server URL; data: URLs are unique already.
function freshUrl(url, stamp) {
  return url.startsWith('data:') ? url : url + '?t=' + stamp;
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = url;
  });
}

// The 3D view is composed in the browser whenever overlayPreview can run, so it
// shows an edit at once; the server render only refines it.
function composesPreview() {
  return Boolean(viewer) && state.viewMode === 'final' && state.source === 'draft';
}

// `layers` (from a split preview): `base` = the render without the pixel
// drawing, `under` = the render with the target mask cleared, and `target` =
// the target id and a copy of its mask as sent. With them the 3D preview shows
// an ERASE at once: erasing a drawn pixel reveals `base`, erasing a mask cell
// reveals `under`. Without them (the server render already has both baked in)
// an erase showed only after the next server render, 0.5-1 s later
// (2026-12-04).
function applyPreviewSkin(skinUrl, maskUrl = null, layers = null) {
  clearTimeout(previewTimer);
  previewTimer = null;
  const seq = ++previewSeq;
  const stamp = Date.now();
  const finalUrl = freshUrl(skinUrl, stamp);
  // An <img> cannot send the X-Editor-Token header, so it authenticates by cookie
  // only. When that cookie is missing the request 401s and onload never fires -
  // which looked exactly like "the skin stopped loading" with no visible error.
  const failed = () => {
    if (seq !== previewSeq) return;
    state.notice = '스킨 이미지를 불러오지 못했습니다 — 로그인이 만료됐을 수 있어요. 새로고침 해주세요.';
    updateStatus();
  };
  const baseUrl = layers && layers.base ? freshUrl(layers.base, stamp) : finalUrl;
  const underUrl = layers && layers.under ? freshUrl(layers.under, stamp) : null;
  Promise.all([loadImage(baseUrl), underUrl ? loadImage(underUrl) : null]).then(([base, under]) => {
    if (seq !== previewSeq) return;
    // The atlas and the eyedropper stamp the drawing on top themselves, so the
    // drawing-free base is the right background for them too.
    state.baseImg = base;
    state.underImg = under;
    state.underTarget = under && layers.target ? layers.target : null;
    scheduleDraw();
    // The server render has no idea about hand-painted brightness, so the
    // drawing vanished as soon as a render landed - which looked like "the
    // paint only shows while I am editing". Reapply the overlay on top.
    overlayPreview();
    // overlayPreview did not take over (Mask view, production): show the render.
    if (viewer && !composesPreview()) viewer.setSkin(maskUrl ? freshUrl(maskUrl, stamp) : finalUrl);
  }, failed);
  $('#skin').src = finalUrl;
}

async function preview() {
  const seq = ++previewSeq;
  // Ask for the mask-cleared render only while a worn mask is being edited: it
  // costs a second render on the server.
  const target = state.editorMode === 'mask' && hasTarget() && targetIsWorn(currentAttr(state.key), state.value)
    ? { id: maskTargetId(), name: maskName(), masks: { [maskName()]: structuredClone(state.masks[maskName()] || null) } }
    : null;
  const r = await apiFetch('/api/preview', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ combo: state.combo, model: state.model, key: state.key, value: state.value,
                           masks: state.masks, mode: hasTarget() ? state.viewMode : 'final', source: state.source,
                           index: JOB_INDEX, split: true, target: target ? target.name : null }),
  });
  const j = await r.json();
  if (seq !== previewSeq) return;
  if (!r.ok) {
    const warn = document.querySelector('#comboWarn');
    if (warn) warn.textContent = 'preview error: ' + (j.error || r.status);
    return;
  }
  if (j.effective) state.effective = j.effective;
  if (j.warnings) {
    state.warnings = j.warnings;
    const warn = document.querySelector('#comboWarn');
    if (warn) warn.textContent = j.warnings.length ? ('⚠ ' + j.warnings.slice(0, 4).join(' · ')) : '';
  }
  if (j.skin) applyPreviewSkin(j.skin, j.mask, { base: j.base, under: j.under, target });
  updateStatus();
}

// ---- UI wiring -------------------------------------------------------------

function renderKeyTabs() {
  const kt = $('#kindTabs'); kt.innerHTML = '';
  for (const key of Object.keys(state.maskable)) {
    const b = document.createElement('button');
    b.textContent = key; b.dataset.key = key;
    b.onclick = () => setKey(key);
    kt.appendChild(b);
  }
  renderValueTabs();
}

function renderValueTabs() {
  const vt = $('#valueTabs'); vt.innerHTML = '';
  for (const value of (state.maskable[state.key] || [])) {
    const b = document.createElement('button');
    b.textContent = value; b.dataset.value = value;
    b.onclick = () => setValue(value);
    vt.appendChild(b);
  }
  // Restore just the selected key/value to the photo-derived seed.
  const restore = document.createElement('button');
  restore.type = 'button';
  restore.className = 'valueRestoreBtn';
  restore.textContent = '사진 추정값으로';
  restore.title = `지금 선택한 ${state.key}.${state.value} 마스크만 사진 기반 시드로 되돌립니다`;
  restore.disabled = JOB;
  restore.onclick = () => restoreValueSeed();
  vt.appendChild(restore);
  syncTabs();
}

// Reset one mask entry (current key/value) to its photo/seed baseline.
async function restoreValueSeed() {
  if (!hasTarget()) { state.notice = NO_TARGET_NOTICE; updateStatus(); return; }
  const name = `${state.key}.${state.value}`;
  const r = await apiFetch(`/api/seed?key=${encodeURIComponent(state.key)}&value=${encodeURIComponent(state.value)}`);
  const j = await r.json();
  if (!r.ok || !j.mask) {
    $('#status').textContent = '사진 추정값 복원 실패';
    return;
  }
  snapshotChange({ ...state.masks, [name]: j.mask }, 'restore ' + name);
  $('#status').textContent = `${name} 사진 추정값으로 복원 — Undo로 취소 가능`;
}

// ---- 3D style switch ---------------------------------------------------------
// Category buttons under the layer button; each opens a column of thumbnails of
// THIS skin with that value applied, rendered by the server and drawn in 3D at a
// 45-degree view. Picking one goes through the attribute panel's own select, so
// it saves (job) or updates the combo (developer) exactly like the panel does.
const stylePick = { open: null, seq: 0, epoch: 0, cache: new Map() };

function attrPanel() {
  return JOB ? jobAttrPanel : (window.maskEditor && window.maskEditor.standalonePanel);
}

function currentAttr(key) {
  const sel = attrPanel()?.selects?.[key];
  return sel ? sel.value : (state.combo ? state.combo[key] : null);
}

function applyAttr(key, value) {
  const sel = attrPanel()?.selects?.[key];
  if (!sel) return false;
  if (sel.value !== value) {
    sel.value = value;
    sel.dispatchEvent(new Event('change'));
  }
  return true;
}

function openCatKeys() {
  return styleCatKeys(STYLE_CATEGORIES.find((c) => c.key === stylePick.open));
}

function markStyleCurrent() {
  const picker = $('#stylePicker');
  if (!picker || !stylePick.open) return;
  for (const item of picker.querySelectorAll('.styleItem')) {
    item.classList.toggle('current', item.dataset.value === currentAttr(item.dataset.key));
  }
}

// A menu holding several attributes names its "none" values by attribute
// (모자 없음 / 후드 없음) and spells out the hood states.
function styleItemLabel(key, value, shared) {
  if (!shared) return attrText(key, value);
  if (value === 'none') return `${JOB_ATTR_LABELS[key] || key} 없음`;
  return key === 'hood' ? `후드 ${attrText(key, value)}` : attrText(key, value);
}

function closeStylePicker() {
  stylePick.open = null;
  stylePick.seq++;
  const picker = $('#stylePicker');
  if (picker) { picker.hidden = true; picker.innerHTML = ''; }
  document.querySelector('.editor')?.classList.remove('pickerOpen');
  for (const b of document.querySelectorAll('#styleCats button')) b.classList.remove('active');
}

// Mask entries edited since the last save. '*' = a whole-mask change (seed,
// reset): send everything. Thumbnails ignore the pixel editor's drawing, so
// drawing never lands here.
const unsavedMaskNames = new Set();

function masksWithoutDrawing(masks) {
  const out = {};
  for (const [k, v] of Object.entries(masks || {})) if (k !== 'overlay') out[k] = v;
  return out;
}

async function fetchVariants(key) {
  // The job editor used to upload its WHOLE mask state (~560 KB) with every
  // thumbnail request - seconds on a phone, twice for the 모자 menu. Send only
  // the entries edited since the last save; the server applies them over the
  // saved overlay.
  let body;
  if (JOB) {
    body = { key, index: JOB_INDEX, model: state.model };
    if (unsavedMaskNames.has('*')) body.masks = masksWithoutDrawing(state.masks);
    else if (unsavedMaskNames.size) {
      body.masks_patch = {};
      for (const name of unsavedMaskNames) if (state.masks[name]) body.masks_patch[name] = state.masks[name];
    }
  } else {
    body = { key, combo: state.combo, model: state.model, masks: masksWithoutDrawing(state.masks), source: state.source };
  }
  const r = await apiFetch(JOB ? `${JOB_API}/variants` : '/api/variants', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail?.message || j.error || String(r.status));
  return j.values || [];
}

function openStylePicker(key) {
  if (stylePick.open === key) { closeStylePicker(); return; }
  closeStylePicker();
  stylePick.open = key;
  for (const b of document.querySelectorAll('#styleCats button')) b.classList.toggle('active', b.dataset.key === key);
  const picker = $('#stylePicker');
  if (!picker) return;
  picker.hidden = false;
  document.querySelector('.editor')?.classList.add('pickerOpen');
  const keys = openCatKeys();
  for (const k of keys) {
    for (const value of visibleValues(k, (state.enums && state.enums[k]) || [])) {
      const item = document.createElement('button');
      item.type = 'button';
      item.className = 'styleItem';
      item.dataset.key = k;
      item.dataset.value = value;
      const text = styleItemLabel(k, value, keys.length > 1);
      item.title = `${JOB_ATTR_LABELS[k] || k}: ${attrText(k, value)}`;
      const wait = document.createElement('span');
      wait.className = 'thumbWait';
      wait.textContent = '…';
      const label = document.createElement('span');
      label.textContent = text;
      item.append(wait, label);
      item.onclick = () => { applyAttr(k, value); markStyleCurrent(); };
      picker.append(item);
    }
  }
  markStyleCurrent();
  loadStyleThumbs(key);
}

// (Re)render the open category's thumbnails from the CURRENT skin. Existing
// images stay up until their replacements are ready, so a refresh after an
// attribute change does not flash the list empty.
// One cache entry per category, valid while nothing that shapes the thumbnails
// changes (stylePick.epoch: attributes, mask edits, body type). It used to hold
// ONE category, so 헤어 -> 모자 -> 헤어 loaded 헤어 again, and every brush
// stroke (drawing included) threw it away.
function thumbEntry(catKey) {
  const ck = `${catKey}|${state.model}|${stylePick.epoch}`;
  for (const k of [...stylePick.cache.keys()]) {
    if (!k.endsWith(`|${stylePick.epoch}`)) stylePick.cache.delete(k);   // stale epochs
  }
  let entry = stylePick.cache.get(ck);
  if (!entry) {
    entry = { thumbs: {}, done: false, pending: null, listeners: new Set() };
    stylePick.cache.set(ck, entry);
  }
  return entry;
}

// Render every thumbnail of a category into its cache entry (once). `onThumb`
// sees the ones already cached at once, then each new one as it lands; a
// second caller joins the request in flight (an open during a prefetch).
async function ensureThumbs(catKey, onThumb = null) {
  const entry = thumbEntry(catKey);
  for (const [id, url] of Object.entries(entry.thumbs)) onThumb?.(id, url);
  if (entry.done) return entry;
  if (onThumb) entry.listeners.add(onThumb);
  if (!entry.pending) {
    const cat = STYLE_CATEGORIES.find((c) => c.key === catKey);
    entry.pending = (async () => {
      try {
        for (const k of styleCatKeys(cat)) {
          for (const v of await fetchVariants(k)) {
            const id = `${k}|${v.value}`;
            if (id in entry.thumbs) continue;
            let url;
            try {
              url = await renderThumb(v.skin, v.parts, { model: state.model, rows: v.rows, view: cat.view });
            } catch (e) {
              console.error(e);
              continue;
            }
            entry.thumbs[id] = url;
            for (const fn of entry.listeners) fn(id, url);
          }
        }
        entry.done = true;
      } finally {
        entry.pending = null;
        entry.listeners.clear();
      }
    })();
  }
  await entry.pending;
  return entry;
}

async function loadStyleThumbs(key) {
  const seq = ++stylePick.seq;
  const picker = $('#stylePicker');
  if (!picker) return;
  const items = {};
  for (const item of picker.querySelectorAll('.styleItem')) items[`${item.dataset.key}|${item.dataset.value}`] = item;
  picker.querySelector('.pickerMsg')?.remove();
  try {
    await ensureThumbs(key, (id, url) => { if (seq === stylePick.seq) showThumb(items[id], url); });
  } catch (e) {
    if (seq !== stylePick.seq) return;
    const msg = document.createElement('div');
    msg.className = 'pickerMsg';
    msg.textContent = '미리보기 실패: ' + e.message;
    picker.prepend(msg);
  }
}

// Warm every category ONCE, shortly after the editor opens, so the first open
// of the menu is instant. Sequential, one request per attribute, and it stops
// at the first failure. Not repeated after edits: thumbnails share the
// server's per-minute render budget with the real preview, so later changes
// refetch only the category that is opened.
let thumbPrefetchTimer = null;
function scheduleThumbPrefetch(delay = 2500) {
  clearTimeout(thumbPrefetchTimer);
  thumbPrefetchTimer = setTimeout(async () => {
    thumbPrefetchTimer = null;
    for (const cat of STYLE_CATEGORIES) {
      if (!state.enums || !state.enums[cat.key]) continue;
      if (state.painting || state.painting3d) { scheduleThumbPrefetch(delay); return; }
      try {
        await ensureThumbs(cat.key);
      } catch {
        return;
      }
    }
  }, delay);
}

// Refresh the open category after an attribute change. Debounced: one panel
// change can fire several updates (a value, then its reset), and each refresh is
// a server render of every value in the category.
let styleRefreshTimer = null;
function refreshStylePicker() {
  stylePick.epoch++;
  markStyleCurrent();
  clearTimeout(styleRefreshTimer);
  styleRefreshTimer = setTimeout(() => {
    styleRefreshTimer = null;
    if (stylePick.open) loadStyleThumbs(stylePick.open);
  }, 250);
}

// Any attribute change (a closure, sleeves, a hat ...) changes what the open
// style category looks like, so its thumbnails are re-rendered at once. Picking
// a value of the open category itself only moves the highlight: each thumbnail
// already shows its own value.
function onAttributesApplied(meta = {}) {
  if (meta.kind === 'attributes' && meta.key && openCatKeys().includes(meta.key)) {
    // The open category's own thumbnails do not change (each shows its own
    // value): carry them over; the other categories are re-warmed when idle.
    const old = stylePick.cache.get(`${stylePick.open}|${state.model}|${stylePick.epoch}`);
    stylePick.epoch++;
    if (old && old.done) stylePick.cache.set(`${stylePick.open}|${state.model}|${stylePick.epoch}`, old);
    markStyleCurrent();
    return;
  }
  refreshStylePicker();
}

function showThumb(item, url) {
  if (!item) return;
  // `null` = nothing to draw (the "none" garment): an explicit empty box.
  const next = url ? document.createElement('img') : document.createElement('span');
  if (url) { next.alt = item.title; next.src = url; } else { next.className = 'thumbWait thumbNone'; next.textContent = '없음'; }
  const current = item.querySelector('img, .thumbWait');
  if (current) current.replaceWith(next); else item.prepend(next);
}

function buildStyleCats() {
  const host = $('#styleCats');
  if (!host) return;
  host.innerHTML = '';
  for (const cat of STYLE_CATEGORIES) {
    if (!state.enums || !state.enums[cat.key]) continue;
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.key = cat.key;
    b.textContent = cat.label;
    b.onclick = () => openStylePicker(cat.key);
    host.append(b);
  }
  // The thumbnail column starts right of the buttons. It sat at a fixed 74px,
  // and the English "Neckwear" made the buttons wider than that, so the column
  // covered the label. Follow the real width (the translation lands after this
  // runs, and the language can be switched live).
  if (!host.dataset.sized && typeof ResizeObserver === 'function') {
    host.dataset.sized = '1';
    const place = () => {
      const picker = $('#stylePicker');
      if (picker && host.offsetWidth) picker.style.left = `${host.offsetLeft + host.offsetWidth + 8}px`;
    };
    new ResizeObserver(place).observe(host);
    place();
  }
}

// Same target, inside the 3D viewer: on mobile the atlas (and its bar) is on
// another tab, so the viewer has to say what a 3D stroke will edit.
function renderViewerTarget() {
  const el = $('#viewerTarget');
  if (!el) return;
  if (!hasTarget()) {
    el.innerHTML = '';
    const span = document.createElement('span');
    span.textContent = '마스크 선택 없음';
    el.append(span);
    el.classList.add('none');
    return;
  }
  el.classList.remove('none');
  el.textContent = '';
  // The layer is shown by the L1/L2 button on the left, so this band carries only
  // the edit target (it used to repeat the layer in a second chip on the right).
  const label = document.createElement('span');
  label.textContent = `수정 중 · ${JOB_ATTR_LABELS[state.key] || state.key} › ${attrText(state.key, state.value)}`
    + (state.hairLength ? ` · ${attrText('hair_length', state.hairLength)}` : '');
  el.append(label);
}

function renderMaskTarget() {
  renderViewerTarget();
  const bar = $('#maskTargetBar');
  if (!bar) return;
  const key = state.key;
  const value = state.value;
  bar.hidden = false;
  // No target is a visible state, not a hidden bar: the skin editor opens on it,
  // and painting is refused until a mask is picked.
  bar.classList.toggle('mtNone', !key || !value);
  // The "pick a mask first" notice is answered once a mask is picked.
  if (key && value && state.notice === NO_TARGET_NOTICE) state.notice = '';
  const valueEl = $('#maskTargetValue');
  if (!key || !value) {
    if (valueEl) valueEl.textContent = '선택된 마스크 없음 — 속성 패널의 "마스크" 버튼으로 고르세요';
    for (const id of ['#maskTargetLengths', '#hairScopeRow', '#maskTargetLayer']) { const el = $(id); if (el) el.hidden = true; }
    const meta = $('#maskTargetMeta'); if (meta) meta.textContent = '';
    return;
  }
  if (valueEl) {
    // Korean names first (what the attribute panel shows), raw key.value small,
    // so the target reads the same in both places.
    valueEl.innerHTML = '';
    const attr = document.createElement('span');
    attr.className = 'mtAttr';
    attr.textContent = JOB_ATTR_LABELS[key] || key;
    const sep = document.createElement('span');
    sep.className = 'mtSep';
    sep.textContent = '›';
    const val = document.createElement('span');
    val.className = 'mtVal';
    val.textContent = attrText(key, value);
    const raw = document.createElement('code');
    raw.className = 'mtRaw';
    raw.textContent = `${key}.${value}`;
    valueEl.append(attr, sep, val, raw);
  }
  // No L1/L2 chip in the atlas's 수정 중 bar (owner request 2026-12-04): the
  // atlas box itself (and the layer-coloured hatching) already says which.
  const layerEl = $('#maskTargetLayer');
  if (layerEl) layerEl.hidden = true;
  // Hair styles hold a grid set per length; the selector says which one the
  // brush writes to and is the only way to reach a different drape.
  const lenBox = $('#maskTargetLengths');
  if (lenBox) {
    const lengths = state.key === HAIR_KEY ? hairLengthsOf(maskName()) : [];
    lenBox.innerHTML = '';
    lenBox.hidden = lengths.length === 0;
    for (const name of lengths) {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = name;
      b.className = name === state.hairLength ? 'active' : '';
      b.onclick = () => setHairLength(name);
      lenBox.appendChild(b);
    }
  }
  const meta = $('#maskTargetMeta');
  if (meta) {
    const box = activeBox();
    // The face only: no L1/L2 in this bar (owner request 2026-12-04).
    const where = box ? box.face : '면 선택 없음';
    meta.textContent = `${where} · model=${state.model}`;
  }
  // Hair styles can store a face per length; offer the explicit scope choice so
  // L1/L2 can differ between lengths instead of always editing the shared copy.
  const scopeRow = $('#hairScopeRow');
  if (scopeRow) {
    const hair = state.key === HAIR_KEY && Boolean(state.hairLength);
    scopeRow.hidden = !hair;
    const info = $('#hairScopeHint');
    if (info && hair) {
      const box = activeBox();
      const entry = state.masks[maskName()];
      const scope = box && entry
        ? writeHairScope(entry, state.hairLength, box.layer, box.face, state.lengthOnly)
        : null;
      info.textContent = scope === 'per-length'
        ? `${state.hairLength} 전용`
        : scope === 'shared' ? '모든 길이 공통' : '';
    }
  }
}

function setHairLength(name) {
  if (state.hairLength === name) return;
  state.hairLength = name;
  // The renderer builds its attributes from `combo`, so the base skin and the 3D
  // view kept drawing the previous length while only the atlas followed this
  // button. Keep the two in sync: this button changes the drawn length too.
  if (state.combo && state.enums?.hair_length?.includes(name)) {
    state.combo.hair_length = name;
    saveCombo();
    syncComboUI();
  }
  renderMaskTarget();
  scheduleDraw();
  schedulePreview(0);
}

// Pick the length to show when a hair_style value is selected. The combo is the
// source of truth for what gets rendered, so the selector follows it; the
// selector writes back to the combo in setHairLength.
function syncHairLength() {
  if (state.key !== HAIR_KEY) { state.hairLength = null; return; }
  const lengths = hairLengthsOf(maskName());
  if (!lengths.length) { state.hairLength = null; return; }
  state.hairLength = nextHairLength({
    lengths,
    current: state.hairLength,
    comboLength: state.combo && state.combo.hair_length,
  });
}

function syncTabs() {
  if (typeof syncMaskTargetUI === 'function') syncMaskTargetUI();
  syncHairLength();
  renderMaskTarget();
  for (const b of document.querySelectorAll('#kindTabs button')) b.classList.toggle('active', b.dataset.key === state.key);
  for (const b of document.querySelectorAll('#valueTabs button[data-value]')) b.classList.toggle('active', b.dataset.value === state.value);
  const restore = document.querySelector('#valueTabs .valueRestoreBtn');
  if (restore) {
    restore.title = `지금 선택한 ${state.key}.${state.value} 마스크만 사진 기반 시드로 되돌립니다`;
  }
}

// Back to "no mask selected" (skin editor's starting state).
function clearMaskTarget() {
  state.key = null;
  state.value = null;
  state.hairLength = null;
  renderKeyTabs();
  syncTabs();
  scheduleDraw(); overlayPreview();
  updateStatus();
}

function setKey(k) {
  if (state.key === k) return;
  state.key = k;
  // Keep a shared value, else restore this key's last value, else the first.
  state.value = pickValue(state.maskable[k] || [], {
    current: state.value, key: k, lastValue: state.lastValue || {},
  });
  if (!JOB && state.combo && state.enums[k] && state.enums[k].includes(state.value)) {
    state.combo[k] = state.value; saveCombo(); syncComboUI();
  }
  renderKeyTabs();
  applyLayer3d();
  scheduleDraw(); overlayPreview();
  if (!JOB) schedulePreview();
  updateStatus();
  syncNapeHint();
}

function setValue(v) {
  if (state.value === v) return;
  state.value = v;
  if (!state.lastValue) state.lastValue = {};
  rememberValue(state.lastValue, state.key, v);
  if (!JOB && state.combo && state.enums[state.key] && state.enums[state.key].includes(v)) {
    state.combo[state.key] = v; saveCombo(); syncComboUI();
  }
  syncTabs(); scheduleDraw(); overlayPreview();
  if (!JOB) schedulePreview();
  updateStatus();
  syncNapeHint();
}

// Atlas tool: hand / paint / erase. `state.mode` (paint/erase) follows it for
// the code that predates the hand.
function setAtlasTool(tool) {
  state.atlasTool = ['hand', 'paint', 'erase'].includes(tool) ? tool : 'hand';
  state.mode = state.atlasTool === 'erase' ? 'erase' : 'paint';
  const map = { hand: '#atlasHandBtn', paint: '#atlasPaintBtn', erase: '#atlasEraseBtn' };
  for (const [name, sel] of Object.entries(map)) {
    const b = $(sel);
    if (b) { b.classList.toggle('active', name === state.atlasTool); b.setAttribute('aria-pressed', String(name === state.atlasTool)); }
  }
  const wrap = $('#atlasWrap');
  if (wrap) wrap.dataset.tool = state.atlasTool;
  updateStatus();
}

function setMode(m) { setAtlasTool(m); }

function setMirror(on) {
  state.mirror = Boolean(on);
  const b = $('#mirrorBtn');
  if (b) { b.setAttribute('aria-pressed', String(state.mirror)); b.classList.toggle('active', state.mirror); }
}

function setBrush(size) {
  const n = Number(size);
  state.brush = BRUSH_SIZES.includes(n) ? n : 1;
  try { localStorage.setItem(BRUSH_STORAGE, String(state.brush)); } catch { /* private mode */ }
  for (const b of document.querySelectorAll('.brushBtn')) {
    const on = Number(b.dataset.brush) === state.brush;
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
  }
  scheduleDraw();
  updateStatus();
}

function setShortcuts(open) {
  const overlay = $('#shortcutOverlay');
  if (!overlay) return;
  overlay.hidden = !open;
  if (open) $('#shortcutClose')?.focus();
  else $('#shortcutBtn')?.focus();
}

function setViewMode(m) {
  state.viewMode = m;
  $('#hoodModeBtn').className = m === 'final' ? 'active' : '';
  $('#maskModeBtn').className = m === 'mask' ? 'active' : '';
  schedulePreview(0);
}

function setSource(src) {
  state.source = src;
  $('#srcBtn').textContent = src === 'draft' ? 'Draft' : 'Production';
  $('#srcBtn').className = src === 'production' ? 'active' : '';
  scheduleDraw(); overlayPreview(); schedulePreview(0); updateStatus();
}

function showPhoto(info) {
  $('#photoName').textContent = info ? info.name : '기본 fixture';
  $('#photoClear').disabled = !info;
}

// Upload a photo: its colours and hair silhouette drive the seeds and the preview.
// Existing drafts are kept; 초기 상태로 / 이 값만 seed로 re-seed from the photo.
async function uploadPhoto(file) {
  const fd = new FormData();
  fd.append('file', file, file.name);
  state.notice = '사진 분석 중… (처음에는 몇 초 걸려요)';
  updateStatus();
  const r = await apiFetch('/api/photo', { method: 'POST', body: fd });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const why = { no_face: '얼굴을 찾지 못했어요', bad_size: '파일이 너무 커요(15MB 이하)',
                  not_an_image: '이미지가 아니에요', unsupported_format: 'JPEG/PNG/WEBP 만 지원해요',
                  classify_failed: `속성 분석(VLM) 실패${j.detail ? ': ' + j.detail : ''}` }[j.error] || j.error || r.status;
    state.notice = '사진 실패: ' + why;
    updateStatus();
    return;
  }
  showPhoto(j);
  // The preview combo follows the photo too; the user can still change any value.
  state.combo = sanitizeCombo(j.attributes || {});
  saveCombo(); syncComboUI();
  const garment = j.attributes ? `${j.attributes.top_garment}/${j.attributes.bottom_garment}, hair ${j.attributes.hair_style}·${j.attributes.hair_length}` : '';
  state.notice = `사진 적용: ${j.name} [${garment}; 속성 출처 ${j.attributes_source}; 미리보기 조합도 맞춤] — '초기 상태로'를 누르면 seed 도 이 사진 기준 (Undo 가능)`;
  updateStatus();
  schedulePreview(0);
}

async function clearPhoto() {
  await apiFetch('/api/photo', { method: 'DELETE' });
  showPhoto(null);
  state.combo = defaultCombo();
  saveCombo(); syncComboUI();
  state.notice = '사진 해제 — 기본 fixture 기준';
  updateStatus();
  schedulePreview(0);
}

function setShowBase(on) {
  state.showBase = on;
  $('#baseBtn').className = on ? 'active' : '';
  scheduleDraw();
}

// The 3D view shows (and paints) one layer at a time, chosen by the L1/L2 button
// over the viewer. Showing both made the overlay shell hide the layer underneath,
// so an L2 edit looked like it had painted nothing.
const LAYER3D_LABEL = { L1: '레이어 1', L2: '레이어 2' };

function applyLayer3d() {
  if (!viewer) return;
  viewer.setEditableLayer(layer3dMeshes(state.layer3d));
  const btn = $('#layer3dBtn');
  if (btn) {
    // Spelled out for people who do not know the L1/L2 jargon; data-layer keeps
    // the short code for styling.
    btn.textContent = LAYER3D_LABEL[state.layer3d] || state.layer3d;
    btn.dataset.layer = state.layer3d;
    const how = IS_TOUCH ? '터치=칠하기' : '클릭=칠하기, 우클릭=지우기';
    btn.title = state.layer3d === 'L1'
      ? `3D에서 레이어 1(피부·옷 바탕)을 칠합니다 (${how}) — 눌러서 레이어 2로`
      : `3D에서 레이어 2(바깥 겉옷·머리 덧층)를 칠합니다 (${how}) — 눌러서 레이어 1로`;
  }
}

function toggleLayer3d() {
  state.layer3d = nextLayer3d(state.layer3d);
  applyLayer3d();
  renderViewerTarget();
}

// Direct-pixel controls: a brightness palette (the hue is the photo's) and the
// mode toggle. Painting a cell also switches its mask bit on; clearing does not
// switch it off.
function renderPalette() {
  const host = $('#palette');
  if (!host) return;
  host.textContent = '';
  for (const shade of PAINT_SHADES) {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.shade = String(shade);
    b.className = state.paintShade === shade ? 'active' : '';
    b.textContent = String(shade);
    // Swatches show the relative darkness so the ramp is readable without
    // knowing the garment colour.
    const lum = Math.max(0, Math.min(255, Math.round(shade * 1.6)));
    b.style.background = `rgb(${lum}, ${lum}, ${lum})`;
    b.title = `명암 ${shade}% (100 = 사진의 옷 색 그대로)`;
    b.onclick = () => { state.paintShade = shade; renderPalette(); };
    host.append(b);
  }
}

// The pixel editor has exactly one active tool: paint / erase / eyedropper.
// They used to be two pieces of state (pixelTool plus an independent `eyedropper`
// flag), so the pencil and the eyedropper could both look selected.
function setPixelTool(tool) {
  state.pixelTool = tool;
  state.eyedropper = tool === 'eyedropper';
  if (viewer && viewer.setOrbitPrimary) viewer.setOrbitPrimary(tool === 'hand');
  const map = { hand: '#viewHandBtn', paint: '#pixelPaintBtn', erase: '#pixelEraseBtn', eyedropper: '#eyedropperBtn' };
  for (const [name, sel] of Object.entries(map)) {
    const b = $(sel);
    if (b) b.classList.toggle('active', name === tool);
  }
  scheduleDraw();
}

// Switch between the mask editor and the full-colour pixel editor.
// The colour lives in the viewer toolbar's square picker; there is no side panel.
function paintSwatchUi() {
  const input = $('#pixelColor');
  if (input && input.value !== state.pixelColor) input.value = state.pixelColor;
}

function setEditorMode(mode) {
  state.editorMode = mode === 'pixel' ? 'pixel' : 'mask';
  document.body.dataset.editorMode = state.editorMode;
  // The pixel editor ignores masks, so a mask left selected only misleads (and
  // would be painted by accident on the way back). Drop it.
  // Coming back to the mask editor re-selects it (2026-12-04): dropping it made
  // the user pick the same mask again after every trip to the pixel editor.
  if (state.editorMode === 'pixel' && hasTarget()) {
    state.lastMaskTarget = { key: state.key, value: state.value };
    clearMaskTarget();
  } else if (state.editorMode === 'mask' && !hasTarget() && state.lastMaskTarget) {
    const { key, value } = state.lastMaskTarget;
    state.lastMaskTarget = null;
    setMaskTarget(key, value);
  }
  // The 3D tools show in both modes; only the eyedropper is pixel-only.
  if (state.editorMode === 'mask' && state.pixelTool === 'eyedropper') setPixelTool('hand');
  // Two buttons side by side; the active one is filled (purple / yellow).
  const maskBtn = $('#maskModeBtn2');
  if (maskBtn) { maskBtn.classList.toggle('active', state.editorMode === 'mask'); maskBtn.setAttribute('aria-pressed', String(state.editorMode === 'mask')); }
  const pixelBtn = $('#pixelModeBtn');
  if (pixelBtn) { pixelBtn.classList.toggle('active', state.editorMode === 'pixel'); pixelBtn.setAttribute('aria-pressed', String(state.editorMode === 'pixel')); }
  paintSwatchUi();
  scheduleDraw();
  overlayPreview();
  updateStatus();
}

function bindPixelEditor() {
  document.body.dataset.editorMode = state.editorMode;
  const maskBtn = $('#maskModeBtn2');
  if (maskBtn) maskBtn.onclick = () => setEditorMode('mask');
  const modeBtn = $('#pixelModeBtn');
  if (modeBtn) modeBtn.onclick = () => setEditorMode('pixel');
  // The page markup marks the mask button active; follow the real start mode.
  if (maskBtn) { maskBtn.classList.toggle('active', state.editorMode === 'mask'); maskBtn.setAttribute('aria-pressed', String(state.editorMode === 'mask')); }
  if (modeBtn) { modeBtn.classList.toggle('active', state.editorMode === 'pixel'); modeBtn.setAttribute('aria-pressed', String(state.editorMode === 'pixel')); }
  // The square picker over the viewer is the only colour control.
  const color = $('#pixelColor');
  if (color) {
    color.value = state.pixelColor;
    color.oninput = (e) => { state.pixelColor = e.target.value; paintSwatchUi(); };
  }
  const hand = $('#viewHandBtn');
  if (hand) hand.onclick = () => setPixelTool('hand');
  const paint = $('#pixelPaintBtn');
  const erase = $('#pixelEraseBtn');
  const dropBtn = $('#eyedropperBtn');
  if (paint) paint.onclick = () => setPixelTool('paint');
  if (erase) erase.onclick = () => setPixelTool('erase');
  if (dropBtn) dropBtn.onclick = () => setPixelTool(state.pixelTool === 'eyedropper' ? 'paint' : 'eyedropper');
  for (const b of document.querySelectorAll('.pixelBrushBtn')) {
    b.setAttribute('aria-pressed', String(Number(b.dataset.brush) === state.brush));
    b.onclick = () => {
      state.brush = Number(b.dataset.brush) || 1;
      for (const o of document.querySelectorAll('.pixelBrushBtn')) {
        o.setAttribute('aria-pressed', String(o === b));
      }
      scheduleDraw();
    };
  }
  const clear = $('#pixelClearBtn');
  if (clear) {
    clear.onclick = () => {
      if (!state.masks.overlay) return;
      txnBegin();
      state.masks.overlay = { grid: null };
      txnCommit();
      historyChanged();
      onMaskChanged({ live: true });
    };
  }
}

function bindPixelMode() {
  const toggle = $('#pixelMode');
  renderPalette();
  const realColor = $('#paintRealColor');
  if (realColor) {
    realColor.checked = state.paintRealColor;
    realColor.onchange = (e) => {
      state.paintRealColor = e.target.checked;
      scheduleDraw();
      overlayPreview();
    };
  }
  if (!toggle) return;
  toggle.checked = state.pixelMode;
  toggle.onchange = (e) => {
    state.pixelMode = e.target.checked;
    const hint = $('#pixelHint');
    if (hint) {
      hint.textContent = state.pixelMode
        ? '명암만 저장 · 색조는 사진 색'
        : '명암만 저장 · 색조는 사진 색';
    }
    // The palette is only meaningful while painting pixels.
    const host = $('#palette');
    if (host) host.style.opacity = state.pixelMode ? '1' : '0.45';
    scheduleDraw();
  };
}

function bind2d() {
  atlasCanvas = $('#atlasCanvas');
  atlasCtx = atlasCanvas.getContext('2d');
  const texel = (e) => texelAt(e.clientX, e.clientY, atlasCanvas.getBoundingClientRect(), state.zoom);
  atlasCanvas.addEventListener('contextmenu', (e) => e.preventDefault());
  const wrap = $('#atlasWrap');
  // Two fingers on the atlas zoom (pinch), whatever the tool.
  const touches = new Map();
  let pinch = null;
  let pan = null;
  const endPan = () => { pan = null; wrap.classList.remove('panning'); };
  wrap.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'touch') return;
    touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (touches.size === 2) {
      const [a, b] = [...touches.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, zoom: state.zoom };
      endPan();
      if (state.painting) endStroke();
    }
  }, { capture: true });
  wrap.addEventListener('pointermove', (e) => {
    if (!touches.has(e.pointerId)) return;
    touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && touches.size >= 2) {
      const [a, b] = [...touches.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      setZoom(pinch.zoom * (d / pinch.d), { clientX: (a.x + b.x) / 2, clientY: (a.y + b.y) / 2 });
    }
  }, { capture: true });
  const dropTouch = (e) => {
    touches.delete(e.pointerId);
    if (touches.size < 2) pinch = null;
  };
  wrap.addEventListener('pointerup', dropTouch, { capture: true });
  wrap.addEventListener('pointercancel', dropTouch, { capture: true });
  atlasCanvas.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 && e.button !== 2) return;
    if (pinch) return;
    const picking = state.editorMode === 'pixel' && state.eyedropper;
    if (e.button === 0 && state.atlasTool === 'hand' && !picking) {
      // Hand: drag the atlas around inside its frame.
      e.preventDefault();
      pan = { x: e.clientX, y: e.clientY, left: wrap.scrollLeft, top: wrap.scrollTop };
      wrap.classList.add('panning');
      try { atlasCanvas.setPointerCapture(e.pointerId); } catch {}
      return;
    }
    const t = texel(e);
    if (!t) return;
    e.preventDefault();
    state.pickExact = e.shiftKey;
    const erase = e.button === 2 || e.shiftKey || state.atlasTool === 'erase';
    if (!beginStroke(t.u, t.v, erase)) return;
    atlasCanvas.setPointerCapture(e.pointerId);
    scheduleDraw(); updateStatus(); overlayPreview();
    schedulePreview(STROKE_THROTTLE_MS, true);
  });
  atlasCanvas.addEventListener('pointermove', (e) => {
    if (pan) {
      if (pinch) { endPan(); return; }
      wrap.scrollLeft = pan.left - (e.clientX - pan.x);
      wrap.scrollTop = pan.top - (e.clientY - pan.y);
      return;
    }
    const t = texel(e);
    state.hover = t;
    if (state.painting && t) {
      extendStroke(t.u, t.v);
      onMaskChanged({ live: true });
    } else {
      scheduleDraw(); updateStatus();
    }
  });
  atlasCanvas.addEventListener('pointerup', endPan);
  atlasCanvas.addEventListener('pointercancel', endPan);
  atlasCanvas.addEventListener('pointerleave', () => {
    if (!state.painting) { state.hover = null; scheduleDraw(); updateStatus(); }
  });
  wrap.addEventListener('wheel', (e) => {
    e.preventDefault();
    wheelAccum += e.deltaY;
    if (Math.abs(wheelAccum) < WHEEL_STEP) return;
    const step = wheelAccum < 0 ? 1 : -1;
    wheelAccum = 0;
    setZoom(state.zoom + step, { clientX: e.clientX, clientY: e.clientY });
  }, { passive: false });
  // The 확대 group is gone from the toolbar (the wheel and +/- keys still zoom),
  // so these are optional: binding a missing element would throw and abort the
  // rest of bindButtons().
  const zoomIn = $('#zoomIn'); if (zoomIn) zoomIn.onclick = () => setZoom(state.zoom + 1);
  const zoomOut = $('#zoomOut'); if (zoomOut) zoomOut.onclick = () => setZoom(state.zoom - 1);
  const zoomFit = $('#zoomFit'); if (zoomFit) zoomFit.onclick = fitZoom;
}

// The 3D eyedropper takes the colour the user is looking at. It used to read
// only the layer the 3D button paints (L2 by default), so on bare skin - where
// L2 is transparent - it found nothing and only hand-drawn pixels could be
// picked (2026-12-03). Try the visible L2 shell first, then the L1 under it.
function eyedrop3d(v, e) {
  const layers = state.layer3d === 'L2' ? ['L2', 'L1'] : ['L1'];
  for (const layer of layers) {
    const hit = v.pickAny(layer, e.clientX, e.clientY);
    if (!hit) continue;
    const box = state.boxes.find((b) => b.face === hit.face && b.layer === layer);
    if (box && pickOverlayColor(box.x + hit.u, box.y + hit.v)) return true;
  }
  return false;
}

function bind3d(v) {
  const canvas = document.querySelector('#viewer canvas');
  if (!canvas) return;
  const hitAt = (e) => v.pickAny(state.layer3d, e.clientX, e.clientY);
  canvas.addEventListener('pointerdown', (e) => {
    // Left paints, right erases (right used to orbit; orbit moved to the wheel
    // drag so the common gesture in 3D is "remove the pixel I just added").
    if (e.button !== 0 && e.button !== 2) return;
    // A left click anywhere in the viewer clears the mask tint, hit or not.
    if (e.button === 0 && state.editorMode === 'mask') dismissTint();
    if (e.button === 0 && state.editorMode === 'pixel' && state.eyedropper) {
      e.preventDefault();
      state.pickExact = e.shiftKey;
      if (eyedrop3d(v, e)) setPixelTool('paint');
      return;
    }
    // Hand: OrbitControls turns this drag into an orbit; never paint.
    if (e.button === 0 && state.pixelTool === 'hand') return;
    const hit = hitAt(e);
    if (!hit) return;
    state.painting3d = true;
    // The 3D view has its own tool (the atlas tool no longer decides it).
    state.stroke = strokeValueForButton(e.button, { mode: state.pixelTool === 'erase' ? 'erase' : 'paint', shift: e.shiftKey });
    txnBegin();
    paintFaceCell(hit.face, state.layer3d, hit.u, hit.v, state.stroke);
    try { canvas.setPointerCapture(e.pointerId); } catch {}
    e.preventDefault();
    onMaskChanged({ live: true });
  });
  canvas.addEventListener('pointermove', (e) => {
    if (!state.painting3d) return;
    const hit = hitAt(e);
    if (hit && paintFaceCell(hit.face, state.layer3d, hit.u, hit.v, state.stroke)) onMaskChanged({ live: true });
  });
  // Commit through endStroke: clearing painting3d here first made the window's
  // pointerup handler bail out, so a 3D stroke was never committed to undo (it
  // stayed in the open transaction and merged into the next 2D stroke).
  const endStroke3d = () => endStroke();
  canvas.addEventListener('pointerup', endStroke3d);
  canvas.addEventListener('pointercancel', endStroke3d);
}

// Clear / fill act on the active box and are one undo step.
function actOnActiveBox(fn) {
  const box = activeBox();
  if (!box) return;
  if (!hasTarget()) { state.notice = NO_TARGET_NOTICE; updateStatus(); return; }
  txnBegin();
  fn(box);
  txnCommit();
  historyChanged();
}

// Automatic saving is off in both editors: a mask edit stays in memory until the
// user presses 저장 (or Ctrl+S). A 4 s timer used to write a half-finished mask
// over the previous draft state, which made edits look like they vanished.
const AUTOSAVE_MS = 0;
let updateJobMeta = () => {};
let syncMaskTargetUI = () => {};

function saveBadge(text = null) {
  const el = $('#saveState');
  if (!el) return;
  let label = text;
  if (label === null) {
    if (state.dirty) label = '저장되지 않음';
    else if (state.savedRevision != null) label = `저장됨 · rev ${state.savedRevision}`;
    else label = '저장됨';
  }
  el.textContent = label;
  el.classList.toggle('dirty', state.dirty);
}

function scheduleAutosave() {
  // Autosave is intentionally disabled (AUTOSAVE_MS = 0); kept as the single
  // place the dirty-flag bookkeeping lives.
  clearTimeout(state.autosaveTimer);
  state.autosaveTimer = null;
}

// Any mask change arms the 4 s autosave and the leave warning.
// Record which mask entries a command touched. True when it touched a mask
// (the pixel editor's drawing does not count: thumbnails leave it out).
function noteMaskEdit(cmd) {
  if (!cmd || cmd.type === 'snapshot') { unsavedMaskNames.add('*'); return true; }
  let any = false;
  for (const c of cmd.changes || []) {
    if (c.overlay) continue;
    if (c.name) unsavedMaskNames.add(c.name);
    any = true;
  }
  return any;
}

function markDirty(cmd = null) {
  if (noteMaskEdit(cmd)) {
    stylePick.epoch++;   // style thumbnails were rendered from the old masks
  }
  state.dirty = true;
  saveBadge();
  scheduleAutosave();
}

async function save(opts = {}) {
  const auto = Boolean(opts.auto);
  if (state.saving) return state.savePromise;
  clearTimeout(state.autosaveTimer);
  state.autosaveTimer = null;
  state.saving = true;
  $('#status').textContent = auto ? '자동 저장 중…' : '저장 중…';
  saveBadge(auto ? '자동 저장 중…' : '저장 중…');
  // What this save carries; edits made while it is in flight stay unsaved.
  const savingNames = new Set(unsavedMaskNames);
  state.savePromise = (async () => {
    try {
      const r = await apiFetch('/api/save', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ masks: state.masks, index: JOB_INDEX }),
      });
      const j = await r.json();
      if (!r.ok || !j.ok) throw new Error(j.message || j.error || r.status);
      for (const n of savingNames) unsavedMaskNames.delete(n);
      state.dirty = false;
      state.savedRevision = j.revision ?? null;
      updateJobMeta(j);
      const where = j.path ? j.path : `rev ${j.revision ?? '?'}`;
      $('#status').textContent = `${auto ? '자동 ' : ''}저장됨: ${where}`;
      saveBadge(`${auto ? '자동 저장됨' : '저장됨'} · ${where}`);
      return j;
    } catch (e) {
      $('#status').textContent = '저장 실패: ' + e.message;
      saveBadge('저장 실패 — 변경 사항이 남아 있어요');
      throw e;
    } finally {
      state.saving = false;
      state.savePromise = null;
      if (state.dirty) scheduleAutosave();
    }
  })();
  return state.savePromise;
}

// Reset every mask to the procedural seed. Combo settings are not touched.
async function resetToSeed() {
  const btn = $('#resetBtn');
  btn.disabled = true;
  $('#status').textContent = '초기 상태(seed) 계산 중…';
  try {
    const r = await apiFetch('/api/seed-all', { cache: 'no-store' });
    const j = await r.json();
    snapshotChange(j.masks, 'reset');
    $('#status').textContent = '초기 상태(procedural seed)로 되돌림 — Undo로 취소 가능';
  } finally {
    btn.disabled = false;
  }
}

function bindButtons() {
  $('#baseBtn').onclick = () => setShowBase(!state.showBase);
  $('#srcBtn').onclick = () => setSource(state.source === 'draft' ? 'production' : 'draft');
  const layer3dBtn = $('#layer3dBtn');
  if (layer3dBtn) layer3dBtn.onclick = toggleLayer3d;
  bindPixelMode();
  bindPixelEditor();
  $('#photoInput').onchange = (e) => { const f = e.target.files && e.target.files[0]; if (f) uploadPhoto(f); e.target.value = ''; };
  $('#photoClear').onclick = clearPhoto;
  for (const [id, tool] of [['#atlasHandBtn', 'hand'], ['#atlasPaintBtn', 'paint'], ['#atlasEraseBtn', 'erase']]) {
    const b = $(id);
    if (b) b.onclick = () => setAtlasTool(tool);
  }
  setAtlasTool(state.atlasTool);
  for (const b of document.querySelectorAll('.brushBtn')) {
    b.onclick = () => setBrush(Number(b.dataset.brush));
  }
  setBrush(state.brush);
  $('#shortcutBtn').onclick = () => setShortcuts(true);
  bindToggle($('#langBtn'), I18N);
  $('#shortcutClose').onclick = () => setShortcuts(false);
  $('#shortcutOverlay').onclick = (e) => {
    if (e.target === e.currentTarget) setShortcuts(false);
  };
  $('#hoodModeBtn').onclick = () => setViewMode('final');
  $('#maskModeBtn').onclick = () => setViewMode('mask');
  const mirrorBtn = $('#mirrorBtn');
  if (mirrorBtn) mirrorBtn.onclick = () => setMirror(!state.mirror);
  setMirror(state.mirror);
  const lengthOnly = $('#lengthOnly');
  if (lengthOnly) {
    // Defaults to on: a length edit should stay with that length unless the user
    // deliberately shares it across all lengths.
    lengthOnly.checked = state.lengthOnly;
    lengthOnly.onchange = (e) => { state.lengthOnly = e.target.checked; renderMaskTarget(); };
  }
  $('#undoBtn').onclick = undo;
  $('#redoBtn').onclick = redo;
  const atlasUndo = $('#atlasUndoBtn'); if (atlasUndo) atlasUndo.onclick = undo;
  const atlasRedo = $('#atlasRedoBtn'); if (atlasRedo) atlasRedo.onclick = redo;
  $('#resetBtn').onclick = resetToSeed;
  $('#clearBtn').onclick = () => actOnActiveBox((box) => {
    for (let v = 0; v < box.h; v++) for (let u = 0; u < box.w; u++) setCell(box, u, v, 0);
  });
  $('#fillBtn').onclick = () => actOnActiveBox((box) => {
    for (let v = 0; v < box.h; v++) for (let u = 0; u < box.w; u++) setCell(box, u, v, 1);
  });
  $('#saveBtn').onclick = () => save().catch(() => {});
  const captureBtn = $('#captureBtn');
  if (captureBtn) captureBtn.onclick = captureViewer;
  $('#seedBtn').onclick = async () => {
    if (!hasTarget()) { state.notice = NO_TARGET_NOTICE; updateStatus(); return; }
    const r = await apiFetch(`/api/seed?key=${encodeURIComponent(state.key)}&value=${encodeURIComponent(state.value)}`);
    const j = await r.json();
    if (!j.mask) return;
    const next = { ...state.masks, [state.key + '.' + state.value]: j.mask };
    snapshotChange(next, 'seed');
    $('#status').textContent = `seed 복원: ${state.key}.${state.value} — Undo로 취소 가능`;
  };
}

// Export the 3D view as it looks now. Nothing is saved: the viewer already shows
// the live draft, so an unsaved edit is captured as-is.
function captureViewer() {
  const url = viewer && viewer.capture ? viewer.capture() : null;
  if (!url) {
    // On mobile the viewer sits on another tab and has no size until shown.
    state.notice = '3D 화면이 보이지 않아 캡처하지 못했어요 — 3D 탭을 연 뒤 다시 눌러주세요';
    updateStatus();
    return;
  }
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  const stamp = `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
  const link = document.createElement('a');
  link.href = url;
  link.download = `skin-3d-${stamp}.png`;
  document.body.append(link);
  link.click();
  link.remove();
  state.notice = '3D 캡처를 저장했어요';
  updateStatus();
}

// Job mode: save the edit, then render the skin from it (a new file the owner gets).
function addJobRenderButton() {
  const bar = document.querySelector('#hgExport') || document.querySelector('#headerActions');
  if (!bar) return;
  const btn = document.createElement('button');
  btn.className = 'primary';
  btn.textContent = '저장하고 스킨 다운로드';
  btn.title = '지금 마스크를 저장한 뒤 이 후보의 스킨 PNG를 내려받습니다';
  const link = document.createElement('a');
  link.rel = 'noopener';
  link.style.fontSize = '16px';
  btn.onclick = async () => {
    btn.disabled = true;
    try {
      await save();
      const r = await apiFetch(`${JOB_API}/render`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        // Render the body type the editor is showing, so the saved PNG matches
        // what the user saw after switching classic/slim.
        body: JSON.stringify({ index: JOB_INDEX, model: state.model }),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.message || r.status);
      link.href = j.skin;
      link.download = j.skin.split('/').pop();
      link.textContent = '스킨 PNG 다운로드';
      state.notice = '스킨을 만들었어요';
    } catch (e) {
      state.notice = '생성 실패: ' + e.message;
    } finally {
      updateStatus();
      btn.disabled = false;
    }
  };
  bar.append(btn, link);
}


// Make one attribute's mask the paint target (used by the row buttons and auto-sync).
function setMaskTarget(key, preferred, open = false) {
  if (!state.maskable || !state.maskable[key]) return;
  if (state.key !== key) setKey(key);
  const { value, fallback } = resolveMaskTarget(state.maskable[key], preferred);
  if (fallback) {
    // Some keys only mask a subset of their values (hood_fit.shallow).
    state.notice = `${key}은(는) ${value} 값만 마스크가 있어 ${value}로 맞췄어요`;
  }
  if (value !== null && state.value !== value) setValue(value);
  syncMaskTargetUI();
  const adv = document.getElementById('jobMaskTarget');
  if (adv && open) adv.open = true;
}

// Job mode: the shared panel, persisted through the per-skin attributes API.
let jobAttrPanel = null;

function buildJobAttributesPanel() {
  jobAttrPanel = buildAttributesPanel({
    enums: state.enums,
    combo: state.combo,
    maskable: state.maskable,
    statusHint: '사진에서 추정한 값 · 바꾸면 이 스킨에만 저장됩니다',
    photoCombo: () => state.jobPhotoCombo || {},
    overrides: () => state.jobAttrOverrides || {},
    hatColor: () => state.jobHatColor || null,
    onMaskTarget: (key, value, open = false) => setMaskTarget(key, value, open),
    busyBefore: async () => { if (state.dirty) await save(); },
    apply: async (body, label, meta) => {
      const r = await apiFetch(`${JOB_API}/attributes`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...body, index: JOB_INDEX }),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail?.message || j.message || j.error || r.status);
      state.jobAttrOverrides = j.overrides || {};
      if (j.hat_mask && typeof j.hat_mask === 'object') {
        Object.assign(state.masks, j.hat_mask);
        scheduleDraw();
        overlayPreview();
      }
      if (Array.isArray(j.override_names)) updateJobMeta(j);
      if (j.hat_color) state.jobHatColor = j.hat_color;
      if (j.revision != null) { state.savedRevision = j.revision; saveBadge(); }
      state.notice = '속성 저장됨';
      // Keep the paint target on whatever this change selected.
      if (meta.kind === 'reset') setMaskTarget(state.key, state.value);
      else if (meta.key && (state.maskable[meta.key] || []).includes(body.attributes?.[meta.key])) {
        setMaskTarget(meta.key, body.attributes[meta.key]);
      }
      if (j.skin) applyPreviewSkin(j.skin);
      else schedulePreview(0);
      updateStatus();
      return j;
    },
    busyAfter: () => updateStatus(),
    onApplied: (_j, meta) => onAttributesApplied(meta),
  });
  return jobAttrPanel.panel;
}


// Standalone: same attributes panel as the per-skin editor, driven by state.combo.
function addStandalonePanels() {
  const controls = document.querySelector('.controls');
  if (!controls || JOB) return;
  const stack = document.createElement('div');
  stack.className = 'jobStack';

  // Developer-only controls: model, presets, draft/production source.
  const devRow = document.createElement('div');
  devRow.className = 'group devOptions';
  devRow.id = 'devOptions';
  const devTitle = document.createElement('span');
  devTitle.className = 'gtitle';
  devTitle.textContent = '개발자 옵션';
  const modelLabel = document.createElement('label');
  modelLabel.className = 'devModel';
  modelLabel.append('model ');
  const modelSel = document.createElement('select');
  modelSel.id = 'devModel';
  for (const m of (state.models || ['classic'])) {
    const o = document.createElement('option');
    o.value = m; o.textContent = m;
    modelSel.append(o);
  }
  modelSel.value = state.model;
  modelSel.onchange = () => {
    state.model = modelSel.value;
    setModelView(state.model);
    if (viewer) viewer.setModel(state.model);
    saveCombo(); syncComboUI(); schedulePreview();
  };
  modelLabel.append(modelSel);
  devRow.append(devTitle, modelLabel);

  const presets = document.createElement('div');
  presets.className = 'devPresets';
  presets.id = 'devPresets';
  for (const preset of COMBO_PRESETS) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = preset.label;
    b.onclick = () => {
      state.combo = { ...defaultCombo(), ...preset.combo };
      saveCombo(); syncComboUI(); schedulePreview();
      standalonePanel?.syncFrom(state.combo);
    };
    presets.append(b);
  }
  devRow.append(presets);
  stack.append(devRow);

  let standalonePanel = null;
  standalonePanel = buildAttributesPanel({
    onApplied: (_j, meta) => onAttributesApplied(meta),
    enums: state.enums,
    combo: state.combo,
    maskable: state.maskable,
    statusHint: '사진에서 추정한 값 · 이 브라우저의 draft에 저장됩니다',
    photoCombo: () => state.jobPhotoCombo || state.defaultsCombo || {},
    overrides: () => state.devAttrOverrides || {},
    hatColor: () => state.jobHatColor || null,
    onMaskTarget: (key, value, open = false) => setMaskTarget(key, value, open),
    onChangeLocal: (key, value) => {
      if (state.combo && state.enums[key]) state.combo[key] = value;
      saveCombo(); syncComboUI();
    },
    apply: async (body, label) => {
      if (body.reset_attributes) {
        for (const key of body.reset_attributes) {
          const base = (state.jobPhotoCombo || state.defaultsCombo || {})[key];
          if (base && state.combo) state.combo[key] = base;
          delete (state.devAttrOverrides || {})[key];
        }
        if (state.combo) {
          saveCombo(); syncComboUI(); schedulePreview();
          standalonePanel?.syncFrom(state.combo);
        }
        return { attributes: { ...state.combo } };
      }
      if (body.reset) {
        state.combo = { ...defaultCombo() };
        state.devAttrOverrides = {};
        saveCombo(); syncComboUI(); schedulePreview();
        standalonePanel?.syncFrom(state.combo);
        return { attributes: { ...state.combo } };
      }
      state.devAttrOverrides = { ...(state.devAttrOverrides || {}), ...(body.attributes || {}) };
      if (body.hat_color) state.jobHatColor = body.hat_color;
      saveCombo(); syncComboUI(); schedulePreview();
      return { attributes: { ...state.combo }, hat_color: state.jobHatColor || null };
    },
  });
  stack.append(standalonePanel.panel);
  controls.prepend(stack);
  window.maskEditor.standalonePanel = standalonePanel;
}

// One compact target picker replaces the old 19-key grid in job mode.
function buildJobMaskTargetPanel() {
  const adv = document.createElement('details');
  adv.className = 'group jobMaskTarget';
  adv.id = 'jobMaskTarget';
  const summary = document.createElement('summary');
  summary.textContent = '고급 · 마스크 직접 편집';

  const row = document.createElement('div');
  row.className = 'jobMaskTargetRow';
  const keySel = document.createElement('select');
  keySel.id = 'jobMaskKey';
  keySel.setAttribute('aria-label', '마스크 속성');
  const valueSel = document.createElement('select');
  valueSel.id = 'jobMaskValue';
  valueSel.setAttribute('aria-label', '마스크 값');
  // "Nothing selected" is a real choice: the editor opens on it.
  const none = document.createElement('option');
  none.value = '';
  none.textContent = '— 선택 안 함 —';
  keySel.append(none);
  for (const key of Object.keys(state.maskable || {})) {
    const o = document.createElement('option');
    o.value = key;
    o.textContent = JOB_ATTR_LABELS[key] || key;
    keySel.append(o);
  }
  row.append(keySel, valueSel);

  const hint = document.createElement('p');
  hint.className = 'hint jobMaskTargetHint';
  hint.innerHTML = '지금 칠하는 마스크: <code id="jobMaskName"></code> · 면은 아틀라스에서 클릭';

  const fillValues = () => {
    valueSel.innerHTML = '';
    const values = (state.maskable && state.maskable[keySel.value]) || [];
    for (const v of values) {
      const o = document.createElement('option');
      o.value = v;
      o.textContent = attrText(keySel.value, v);
      valueSel.append(o);
    }
    valueSel.value = values.includes(state.value) ? state.value : (values[0] ?? '');
    valueSel.disabled = values.length === 0;
  };

  keySel.onchange = () => {
    if (!keySel.value) clearMaskTarget();
    else setKey(keySel.value);
    fillValues();
    syncMaskTargetUI();
  };
  valueSel.onchange = () => {
    setValue(valueSel.value);
    syncMaskTargetUI();
  };

  syncMaskTargetUI = () => {
    if (!keySel) return;
    keySel.value = state.key || '';
    fillValues();
    if (state.value) valueSel.value = state.value;
    const code = document.getElementById('jobMaskName');
    if (code) {
      code.textContent = hasTarget()
        ? `${state.key}.${state.value} (${state.layer || '—'} · ${state.face || '—'})`
        : '선택 없음';
    }
  };

  adv.append(summary, row, hint);
  syncMaskTargetUI();
  return adv;
}

// Candidate tabs, saved-mask overrides and revision history (job mode only).
// Body type switch shared by the job editor. The atlas re-lays out the arms (and
// uses the slim sub-face overrides) while the server re-renders the skin at the
// chosen model, so the preview and the saved PNG both match the selection.
function switchSkinModel(model) {
  if (!state.models.includes(model) || state.model === model) return;
  state.model = model;
  setModelView(model);
  if (viewer) viewer.setModel(model);
  saveCombo();
  syncComboUI();
  for (const b of document.querySelectorAll('.modelSwitch button')) {
    b.classList.toggle('active', b.dataset.model === model);
    b.setAttribute('aria-pressed', b.dataset.model === model ? 'true' : 'false');
  }
  refreshStylePicker();   // thumbnails are model-specific (arm width)
  renderMaskTarget();
  scheduleDraw();
  schedulePreview(0);
}

function addJobPanels() {
  const controls = document.querySelector('.controls');
  if (!controls || !JOB) return;
  const stack = document.createElement('div');
  stack.className = 'jobStack';

  // 0. Body type: the same skin on a classic (4px arm) or slim (3px arm) model.
  // The atlas layout and the rendered skin both follow it, so a user can check
  // whether their skin works on either body before downloading.
  if ((state.models || []).length > 1) {
    const group = document.createElement('div');
    group.className = 'group jobModel';
    const title = document.createElement('span');
    title.className = 'gtitle';
    title.textContent = '체형';
    const wrap = document.createElement('span');
    wrap.className = 'modelSwitch';
    wrap.setAttribute('role', 'group');
    wrap.setAttribute('aria-label', '스킨 체형');
    for (const m of state.models) {
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.model = m;
      b.textContent = m === 'slim' ? '슬림 (3px)' : '클래식 (4px)';
      b.className = m === state.model ? 'active' : '';
      b.setAttribute('aria-pressed', m === state.model ? 'true' : 'false');
      b.onclick = () => switchSkinModel(m);
      wrap.append(b);
    }
    group.append(title, wrap);
    stack.append(group);
  }

  // 1. Candidate tabs: the same skin, one URL per candidate.
  if (state.jobCandidates.length > 1) {
    const nav = document.createElement('div');
    nav.className = 'group jobCandidates';
    nav.setAttribute('role', 'tablist');
    nav.setAttribute('aria-label', '스킨 후보 선택');
    for (const n of state.jobCandidates) {
      const a = document.createElement('a');
      a.className = `candidateTab${n === JOB_INDEX ? ' active' : ''}`;
      a.href = `${location.pathname}?index=${n}`;
      a.textContent = `후보 ${n}`;
      a.setAttribute('role', 'tab');
      a.setAttribute('aria-selected', n === JOB_INDEX ? 'true' : 'false');
      nav.append(a);
    }
    stack.append(nav);
  }

  // 2. Clothing/headwear.
  stack.append(buildJobAttributesPanel());

  // 3. Masks that differ from this candidate's baseline.
  const overrides = document.createElement('details');
  overrides.className = 'group jobOverrides';
  const ovTitle = document.createElement('span');
  ovTitle.className = 'gtitle';
  const ovList = document.createElement('div');
  ovList.className = 'jobOverrideList';
  const ovSummary = document.createElement('summary');
  ovSummary.append(ovTitle);
  overrides.open = (state.jobOverrideNames || []).length > 0;
  overrides.append(ovSummary, ovList);
  const renderOverrides = () => {
    const names = state.jobOverrideNames || [];
    ovTitle.textContent = `직접 칠한 마스크 (${names.length})`;
    ovList.innerHTML = '';
    if (!names.length) {
      const empty = document.createElement('p');
      empty.className = 'hint';
      empty.textContent = '없음 — 모두 사진 기준입니다';
      ovList.append(empty);
      return;
    }
    for (const name of names) {
      const row = document.createElement('div');
      row.className = 'jobOverrideRow';
      const label = document.createElement('code');
      label.textContent = name;
      const back = document.createElement('button');
      back.type = 'button';
      back.textContent = '되돌리기';
      back.onclick = async () => {
        const dot = name.indexOf('.');
        if (dot < 0) return;
        const key = name.slice(0, dot);
        const value = name.slice(dot + 1);
        back.disabled = true;
        try {
          const r = await apiFetch(`/api/seed?key=${encodeURIComponent(key)}&value=${encodeURIComponent(value)}`);
          const j = await r.json();
          if (!r.ok || !j.mask) throw new Error(j.message || j.error || r.status);
          snapshotChange({ ...state.masks, [name]: j.mask }, 'revert ' + name);
          $('#status').textContent = `${name} 되돌림 — 4초 뒤 자동 저장`;
        } catch (e) {
          back.disabled = false;
          $('#status').textContent = '되돌리기 실패: ' + e.message;
        }
      };
      row.append(label, back);
      ovList.append(row);
    }
  };
  renderOverrides();
  stack.append(overrides);

  // 4. Saved revision history (newest first).
  const history = document.createElement('details');
  history.className = 'group jobHistory';
  const hTitle = document.createElement('span');
  hTitle.className = 'gtitle';
  hTitle.textContent = '저장 기록';
  const hRow = document.createElement('div');
  hRow.className = 'jobHistoryRow';
  const hSelect = document.createElement('select');
  hSelect.id = 'jobHistorySelect';
  hSelect.setAttribute('aria-label', '복원할 저장 리비전');
  const hBtn = document.createElement('button');
  hBtn.type = 'button';
  hBtn.textContent = '이 리비전으로';
  const renderHistory = () => {
    const entries = state.jobHistory || [];
    hSelect.innerHTML = '';
    if (!entries.length) {
      const o = document.createElement('option');
      o.textContent = '저장 기록 없음';
      o.value = '';
      hSelect.append(o);
      hBtn.disabled = true;
      return;
    }
    hBtn.disabled = false;
    for (const e of entries) {
      const o = document.createElement('option');
      o.value = String(e.revision);
      const when = e.saved_at ? new Date(e.saved_at).toLocaleString('ko-KR', {
        month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
      }) : '';
      o.textContent = `rev ${e.revision}${when ? ' · ' + when : ''}`;
      hSelect.append(o);
    }
  };
  hBtn.onclick = async () => {
    const revision = Number(hSelect.value);
    if (!revision) return;
    if (!window.confirm(I18N.t(`rev ${revision} 상태로 되돌릴까요? 지금 편집은 새 리비전으로 남습니다.`))) return;
    hBtn.disabled = true;
    try {
      const r = await apiFetch(`${JOB_API}/restore`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ index: JOB_INDEX, revision }),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.message || r.status);
      state.dirty = false;
      window.location.reload();
    } catch (e) {
      hBtn.disabled = false;
      $('#status').textContent = '복원 실패: ' + e.message;
    }
  };
  hRow.append(hSelect, hBtn);
  const hSummary = document.createElement('summary');
  hSummary.append(hTitle);
  history.append(hSummary, hRow);
  renderHistory();
  stack.append(history);
  // The user editor has no "고급 · 마스크 직접 편집" section (owner request,
  // 2026-12-03): masks are picked with each attribute's 마스크 button, and the
  // raw key/value picker, face fill/clear and seed restore are developer tools.
  // The elements stay in the DOM (their handlers are bound at boot), hidden.
  for (const id of ['faceActions', 'fileSection']) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  }

  updateJobMeta = (j) => {
    if (Array.isArray(j.override_names)) {
      state.jobOverrideNames = j.override_names;
      renderOverrides();
    }
    if (Array.isArray(j.history)) {
      state.jobHistory = j.history;
      renderHistory();
    }
  };

  controls.prepend(stack);
}

window.addEventListener('pointerup', endStroke);
window.addEventListener('mouseup', endStroke);
// Unsaved mask edits block a silent tab close; autosave normally clears this in 4 s.
window.addEventListener('beforeunload', (e) => {
  if (!state.dirty) return;
  e.preventDefault();
  e.returnValue = '';
});
window.addEventListener('keydown', (e) => {
  if (e.target && /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  const mod = e.ctrlKey || e.metaKey;
  const k = e.key.toLowerCase();
  if (mod && k === 'z' && !e.shiftKey) { e.preventDefault(); undo(); }
  else if (mod && (k === 'y' || (k === 'z' && e.shiftKey))) { e.preventDefault(); redo(); }
  else if (mod && k === 's') { e.preventDefault(); save().catch(() => {}); }
  else if (!mod && BRUSH_SIZES.map(String).includes(e.key)) { setBrush(Number(e.key)); }
  else if (!mod && e.key === '?') { e.preventDefault(); setShortcuts(true); }
  else if (e.key === 'Escape') { setShortcuts(false); }
  else if (!mod && (e.key === '+' || e.key === '=')) setZoom(state.zoom + 1);
  else if (!mod && (e.key === '-' || e.key === '_')) setZoom(state.zoom - 1);
});

// Developer editor only: publish selected draft masks into the production asset.
function initPublish() {
  const btn = $('#publishBtn');
  if (!btn) return;
  if (JOB) { btn.remove(); return; }
  btn.hidden = false;
  btn.onclick = openPublishDialog;
}

function publishDialog(payload) {
  const diff = payload.diff || {};
  const stubs = new Set(payload.stubs || []);
  const added = diff.added || [];
  const changed = diff.changed || [];
  // Changed keys first, then new keys, then placeholders. The user's job here is
  // to review what actually moved, so the untouched stubs must not push edits
  // below the fold (the list used to be plain alphabetical).
  const hairLengths = payload.hair_lengths || {};
  const shapes = payload.shapes || {};
  // Key -> ['L2/r_arm.left', ...]: publishing one of these makes every render of
  // that value fail the mirror check, so the site reports 렌더 실패.
  const asymmetric = payload.asymmetric || {};
  const candidates = [...new Set([...changed, ...added, ...stubs])].sort();
  const rank = (key) => (stubs.has(key) ? 2 : changed.includes(key) ? 0 : 1);
  candidates.sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
  const overlay = document.createElement('div');
  overlay.className = 'publishOverlay';
  const panel = document.createElement('div');
  panel.className = 'publishPanel';
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-modal', 'true');
  panel.setAttribute('aria-labelledby', 'publishTitle');

  const title = document.createElement('h2');
  title.id = 'publishTitle';
  title.textContent = '프로덕션에 반영';
  const summary = document.createElement('p');
  summary.className = 'publishSummary';
  summary.textContent = `초안 키 ${payload.draft_keys ?? '?'} · 프로덕션 키 ${payload.prod_keys ?? '?'}`
    + ` · 변경 ${changed.length} · 새 키 ${added.length}`
    + (stubs.size ? ` · 시드 없음 ${stubs.size}` : '');
  const notice = document.createElement('p');
  notice.className = 'publishNotice';
  notice.textContent = '변경된 키만 기본 선택됩니다. 새 키는 직접 선택해야 하며, 반영 후 커밋/PR/배포가 필요합니다.'
    + (stubs.size ? ' "시드 없음" 키는 에디터가 한 번도 시드하지 않은 빈 마스크예요 — 그대로 반영하면 기존 마스크가 지워집니다.' : '')
    // Publishing a one-sided arm/leg grid makes every render of that value fail
    // the mirror invariant, and the site then answers 렌더 실패 for the photo.
    + (Object.keys(asymmetric).length
      ? ` ⚠ 좌우가 다른 마스크: ${Object.entries(asymmetric).map(([k, f]) => `${k} (${f.join(', ')})`).join(' · ')} — 이대로 반영하면 그 스타일은 렌더 실패합니다.`
      : '');
  const list = document.createElement('div');
  list.className = 'publishList';

  // Hair styles store one grid set per length. Publishing a whole key replaces
  // all four lengths, so offer a checkbox per length that actually differs and
  // default to exactly those: editing `medium` must not republish the others.
  const scopes = new Map();
  const lengthInputs = new Map();
  const syncRow = (key) => {
    const box = list.querySelector(`input[data-key="${CSS.escape(key)}"]`);
    if (!box) return;
    const inputs = lengthInputs.get(key);
    if (!inputs) return;
    box.indeterminate = inputs.some((i) => i.checked) && !inputs.every((i) => i.checked);
  };

  for (const key of candidates) {
    const isStub = stubs.has(key);
    const row = document.createElement('label');
    row.className = isStub ? 'publishRow stub' : 'publishRow';
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.value = key;
    box.dataset.key = key;
    // A stub is never preselected: merging an all-zero placeholder over a real
    // mask erases it (that is how the hood got wiped).
    box.checked = !isStub && changed.includes(key);
    const code = document.createElement('code');
    code.textContent = key;
    // A new key has no "before", so its tag says what it paints instead: an L2-only
    // edit on a never-shipped top otherwise reads as nothing at all.
    const shape = (shapes && shapes[key]) || null;
    const shapeText = shape ? Object.entries(shape)
      .map(([layer, info]) => (info && typeof info === 'object'
        ? `${layer} ${info.cells}` : `${layer} ${info}`))
      .join(' · ') : '';
    const tag = document.createElement('span');
    tag.className = `publishTag ${isStub ? 'stub' : added.includes(key) ? 'add' : 'change'}`;
    tag.textContent = isStub ? '시드 없음' : added.includes(key) ? `새 키 · ${shapeText}` : '변경';
    // An explicit way out per row: unchecking a key used to be the only way to
    // say "not this one", which is easy to miss on a long list.
    const drop = document.createElement('button');
    drop.type = 'button';
    drop.className = 'publishDrop';
    drop.textContent = '취소';
    drop.title = '이 키는 반영하지 않습니다';
    drop.onclick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      box.checked = false;
      const inputs = lengthInputs.get(key);
      if (inputs) for (const i of inputs) i.checked = false;
      scopes.delete(key);
      row.classList.add('dropped');
      tag.textContent = '제외';
      tag.className = 'publishTag stub';
    };
    row.append(box, code, tag, drop);
    list.append(row);

    const info = hairLengths[key];
    if (isStub || !info) {
      box.onchange = () => {
        row.classList.toggle('dropped', !box.checked);
        if (!box.checked) { tag.textContent = '제외'; tag.className = 'publishTag stub'; }
        else { tag.textContent = added.includes(key) ? '새 키' : '변경';
               tag.className = `publishTag ${added.includes(key) ? 'add' : 'change'}`; }
      };
      continue;
    }
    const moved = [...(info.changed || []), ...(info.added || [])];
    const shared = info.shared || [];
    // A hair entry also has a shared level (head silhouette, and anything painted
    // without "이 길이만"). Those edits are not tied to one length, so listing only
    // `lengths` made them show as "changed" with nothing to review underneath —
    // which is what made `short`'s long/very_long edits look unreported.
    if (shared.length) {
      const note = document.createElement('div');
      note.className = 'publishShared';
      note.textContent = `공유 면 변경: ${shared.join(', ')} — 길이별 편집이 아니라 모든 길이에 적용됩니다`;
      list.append(note);
    }
    if (!moved.length) continue;
    const sub = document.createElement('div');
    sub.className = 'publishLengths';
    const inputs = [];
    for (const length of moved) {
      const lab = document.createElement('label');
      lab.className = 'publishLength';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.value = length;
      cb.checked = true;
      cb.onchange = () => {
        const picked = inputs.filter((i) => i.checked).map((i) => i.value);
        if (picked.length) scopes.set(key, picked);
        else scopes.delete(key);
        syncRow(key);
      };
      inputs.push(cb);
      const name = document.createElement('span');
      name.textContent = length;
      lab.append(cb, name);
      sub.append(lab);
    }
    lengthInputs.set(key, inputs);
    scopes.set(key, moved.slice());
    list.append(sub);
    box.onchange = () => {
      for (const i of inputs) i.checked = box.checked;
      if (box.checked) {
        scopes.set(key, inputs.map((i) => i.value));
        row.classList.remove('dropped');
        tag.textContent = added.includes(key) ? '새 키' : '변경';
        tag.className = `publishTag ${added.includes(key) ? 'add' : 'change'}`;
      } else {
        scopes.delete(key);
      }
      syncRow(key);
    };
  }
  if (!candidates.length) {
    const empty = document.createElement('p');
    empty.className = 'hint';
    empty.textContent = '반영할 변경이 없어요.';
    list.append(empty);
  }

  const actions = document.createElement('div');
  actions.className = 'publishActions';
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.textContent = '닫기';
  const confirm = document.createElement('button');
  confirm.type = 'button';
  confirm.className = 'primary';
  confirm.textContent = '선택 반영';
  confirm.disabled = !candidates.length;
  const clearAll = document.createElement('button');
  clearAll.type = 'button';
  clearAll.textContent = '모두 해제';
  clearAll.title = '모든 키의 선택을 해제합니다 (실제로는 아무것도 반영되지 않음)';
  clearAll.onclick = () => {
    for (const b of list.querySelectorAll('input[data-key]')) b.checked = false;
    for (const b of list.querySelectorAll('.publishLengths input')) b.checked = false;
    for (const r of list.querySelectorAll('.publishRow')) r.classList.add('dropped');
    for (const t of list.querySelectorAll('.publishTag')) { t.textContent = '제외'; t.className = 'publishTag stub'; }
    scopes.clear();
  };
  actions.append(clearAll, cancel, confirm);

  const status = document.createElement('p');
  status.className = 'publishStatus';
  status.setAttribute('role', 'status');

  const close = () => {
    overlay.remove();
    document.removeEventListener('keydown', onKey);
  };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  cancel.onclick = close;
  overlay.onclick = (e) => { if (e.target === overlay) close(); };
  document.addEventListener('keydown', onKey);

  confirm.onclick = async () => {
    // Only the key rows (input[data-key]); the per-length boxes live in the same
    // list and would otherwise be collected as if they were keys.
    const keys = [...list.querySelectorAll('input[data-key]:checked')].map((box) => box.value);
    if (!keys.length) { status.textContent = '반영할 키를 선택해주세요.'; return; }
    confirm.disabled = true;
    status.textContent = '반영 중…';
    try {
      const r = await apiFetch('/api/publish', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        // Send the per-length selection so publishing `medium` does not also
        // replace the style's other lengths.
        body: JSON.stringify({
          keys,
          length_scopes: Object.fromEntries(
            keys.filter((k) => scopes.has(k)).map((k) => [k, scopes.get(k)])),
        }),
      });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status);
      status.textContent = `반영됨: ${j.keys.length}개 키 · asset ${j.entries}개 · SHA ${String(j.sha256).slice(0, 12)}…${j.backup ? ' · 백업 ' + j.backup : ''}`;
      for (const box of list.querySelectorAll('input')) box.disabled = true;
      $('#status').textContent = `프로덕션 asset 갱신됨 (${j.keys.length} keys) — 테스트 후 커밋/PR/배포하세요`;
    } catch (e) {
      confirm.disabled = false;
      status.textContent = '반영 실패: ' + e.message;
    }
  };

  panel.append(title, summary, notice, list, actions, status);
  overlay.append(panel);
  document.body.append(overlay);
  const first = list.querySelector('input');
  (first || cancel).focus();
}

async function openPublishDialog() {
  const btn = $('#publishBtn');
  if (btn) btn.disabled = true;
  try {
    const r = await apiFetch('/api/publish/diff', { cache: 'no-store' });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.status);
    publishDialog(j);
  } catch (e) {
    $('#status').textContent = '프로덕션 반영 불가: ' + e.message;
  } finally {
    if (btn) btn.disabled = false;
  }
}

// Phones get one pane at a time: atlas / 3D / attributes.
const MOBILE_TAB_STORAGE = 'skinmaker.editorTab.v1';
const MOBILE_TABS = ['atlas', 'preview', 'attrs'];

function setMobileTab(tab, { persist = true } = {}) {
  const next = MOBILE_TABS.includes(tab) ? tab : 'atlas';
  document.body.dataset.mobileTab = next;
  for (const b of document.querySelectorAll('.mobileTab')) {
    const on = b.dataset.mobileTab === next;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  }
  if (persist) {
    try { localStorage.setItem(MOBILE_TAB_STORAGE, next); } catch { /* private mode */ }
  }
  if (next === 'preview') requestAnimationFrame(() => viewer?.resize?.());
}

function initMobileTabs() {
  const nav = document.querySelector('#mobileTabs');
  if (!nav) return;
  let saved = 'atlas';
  try { saved = localStorage.getItem(MOBILE_TAB_STORAGE) || 'atlas'; } catch { /* private mode */ }
  setMobileTab(saved, { persist: false });
  for (const b of nav.querySelectorAll('.mobileTab')) {
    b.onclick = () => setMobileTab(b.dataset.mobileTab);
  }
  nav.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const tabs = [...nav.querySelectorAll('.mobileTab')];
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    e.preventDefault();
    const next = (i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length;
    tabs[next].focus();
    setMobileTab(tabs[next].dataset.mobileTab);
  });
}

async function boot() {
  const r = await apiFetch('/api/defaults?t=' + Date.now(), { cache: 'no-store' });
  if (!r.ok) {
    $('#status').textContent = '접근 토큰이 필요해요 — 토큰을 입력한 뒤 새로고침하세요';
    return;
  }
  const j = await r.json();
  state.faces = j.faces; state.dims = j.dims; state.layers = j.layers;
  state.maskable = j.maskable; state.masks = j.masks;
  // Legacy flat paint (one grid shared by L1 and L2) becomes per-layer here.
  for (const entry of Object.values(state.masks || {})) migratePaint(entry);
  state.enums = j.enums || {}; state.defaults = j.defaults || {};
  state.models = j.models || ['classic']; state.defaultsCombo = j.combo || {};
  if (!JOB && j.photo_combo) state.jobPhotoCombo = j.photo_combo;
  if (j.photo_colors) state.photoColors = j.photo_colors;
  state.comboKeys = Object.keys(state.enums);
  state.atlasRects = j.atlas.rects;
  state.slimRects = j.slim.atlas.rects;
  state.slimSubFaces = j.slim.sub_faces;
  // For a job the editor starts on the body type this skin was generated with;
  // `models` is now the switchable list, so take the record's model explicitly.
  const loaded = JOB
    ? { combo: sanitizeCombo(j.combo), model: j.model || (j.models || ['classic'])[0] }
    : loadCombo();
  state.combo = loaded.combo; state.model = loaded.model;
  if (JOB) state.jobHatColor = j.hat_color || null;
  if (JOB) {
    state.jobCandidates = Array.isArray(j.candidates) ? j.candidates : [1];
    state.jobOverrideNames = Array.isArray(j.override_names) ? j.override_names : [];
    state.jobHistory = Array.isArray(j.history) ? j.history : [];
    state.savedRevision = j.revision ?? null;
    state.jobPhotoCombo = j.photo_combo || {};
    state.jobAttrOverrides = j.attribute_overrides || {};
  }
  setModelView(state.model);
  // Both editors open with NO mask selected (the developer editor used to start
  // on hood.up, its first key, so a first stroke silently edited the hood).
  // Painting is refused until a mask is picked.
  state.key = null;
  state.value = null;
  const first = state.boxes.find((b) => b.layer === 'L1' && b.face === 'head.front') || state.boxes[0];
  state.layer = first.layer;
  state.face = first.face;
  renderCombo(); renderKeyTabs(); bind2d(); bindButtons();
  setShowBase(true);
  historyChanged();
  saveBadge();
  if (!JOB) apiFetch('/api/photo', { cache: 'no-store' }).then((r) => r.json()).then(showPhoto).catch(() => {});
  if (JOB) { addJobRenderButton(); addJobPanels(); } else { addStandalonePanels(); }
  fitZoom();
  scheduleDraw();
  try {
    viewer = initViewer($('#viewer'));
    window.maskEditor.viewer = viewer;
    setPixelTool(state.pixelTool);   // the hand: orbit on a plain drag
    scheduleThumbPrefetch(3000);      // style menu thumbnails, warmed while idle
    viewer.setModel(state.model);
    applyLayer3d();
    bind3d(viewer);
    buildStyleCats();
  } catch (e) {
    console.error(e);
    $('#status').textContent = '3D 뷰어 초기화 실패(WebGL): ' + e.message + ' — 2D atlas로 편집 가능';
  }
  initMobileTabs();
  initPublish();
  schedulePreview(0);
}

window.maskEditor = { state, viewer: null, setCombo, saveCombo, loadCombo, renderCombo, paintTexel, drawAtlasNow, undo, redo, setMobileTab, setMaskTarget, setAtlasTool: (t) => setAtlasTool(t), setPixelTool: (t) => setPixelTool(t) };
boot();
