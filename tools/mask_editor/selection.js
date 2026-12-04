// Value picker for the mask-editor key/value tabs.
//
// Switching the mask key used to always jump back to the key's first value,
// which made it painful to work on hair_style / hair_length pairs. The rules
// below keep what the user was doing:
//
// 1. a value shared by the new key (e.g. `short`) is kept as-is,
// 2. otherwise the value last chosen for that key is restored,
// 3. otherwise the key's first value is used.
//
// `lastValue` maps key -> value and is updated whenever a value is chosen.

export function rememberValue(lastValue, key, value) {
  lastValue[key] = value;
  return lastValue;
}

export function pickValue(values, { current = null, key = null, lastValue = {} } = {}) {
  const list = Array.isArray(values) ? values : [];
  if (!list.length) return null;
  if (current !== null && list.includes(current)) return current;
  const remembered = key !== null ? lastValue[key] : null;
  if (remembered !== null && remembered !== undefined && list.includes(remembered)) return remembered;
  return list[0];
}

// Target resolution for the per-attribute "마스크" button: the requested value
// when this key can mask it, else the first maskable value plus a notice.
export function resolveMaskTarget(values, preferred) {
  const list = Array.isArray(values) ? values : [];
  if (!list.length) return { value: null, fallback: false };
  if (list.includes(preferred)) return { value: preferred, fallback: false };
  return { value: list[0], fallback: true };
}

// A hair_style entry nests one grid set per length. The length selector and the
// attribute panel's hair_length dropdown both change what gets rendered, so they
// must agree: the combo drives the renderer, and the selector writes back to it.
export function nextHairLength({ lengths = [], current = null, comboLength = null } = {}) {
  if (!lengths.length) return null;
  if (lengths.includes(comboLength)) return comboLength;
  if (lengths.includes(current)) return current;
  return lengths[0];
}

// Where a hair face lives, mirroring skinmaker.attribute_masks.get_hair_mask:
// a per-length grid wins when the face exists there, otherwise the entry's
// shared grid. The editor used to read per-length only, so the shared head
// silhouette (head.top/front/left/right/back) looked empty and a click created an
// empty per-length grid there - erasing the hair.
export const HAIR_SHARED_FACE = /^head\.(top|front|left|right|back)$/;

export function readHairFace(entry, length, layer, face) {
  const per = entry && entry.lengths && entry.lengths[length];
  const perGrid = per && per[layer] && per[layer][face];
  if (perGrid) return perGrid;
  return (entry && entry[layer] && entry[layer][face]) || null;
}

// The per-length grid a write lands in, created on first touch. "이 길이만" moves a
// shared silhouette face into one length, and the renderer then reads ONLY that
// per-length grid for the face (AM.get_hair_mask). It used to start blank, so the
// first click on head.right left one cell and the whole face went bald
// (2026-12-04). It now starts as a copy of the shared grid the atlas was showing;
// a face with no shared grid (the nape, the drape) still starts blank.
export function forkHairFace(entry, length, layer, face, blankGrid) {
  if (!entry.lengths) entry.lengths = {};
  if (!entry.lengths[length]) entry.lengths[length] = { L1: {}, L2: {} };
  const per = entry.lengths[length];
  if (!per[layer]) per[layer] = {};
  if (!per[layer][face]) {
    const shared = entry[layer] && entry[layer][face];
    per[layer][face] = Array.isArray(shared) ? shared.map((row) => row.slice()) : blankGrid();
  }
  return per[layer][face];
}

// Whether the 3D preview may stamp the mask target's paint/tint over the server
// render: only while the skin actually wears that value. Picking a hat makes it
// the target; 모자 없음 has no mask, so the target stayed the beanie and its 279
// painted L2 cells kept drawing a hat on a hatless head (2026-12-04). `current`
// null = the editor has no attribute value to compare (stamp as before).
export function targetIsWorn(current, value) {
  return current == null || current === value;
}

// Which container a write should target. Faces that already exist somewhere keep
// living there; a brand-new face follows the renderer's rule: length-varying
// faces (the nape, the body drape) go per-length, the silhouette stays shared.
export function writeHairScope(entry, length, layer, face, lengthOnly = false) {
  const per = entry && entry.lengths && entry.lengths[length];
  if (per && per[layer] && per[layer][face]) return 'per-length';
  // "이 길이만" lets the user turn a shared silhouette face into a per-length
  // one, which is how L2 hair is made to differ between lengths.
  if (lengthOnly) return 'per-length';
  if (entry && entry[layer] && entry[layer][face]) return 'shared';
  return HAIR_SHARED_FACE.test(face) ? 'shared' : 'per-length';
}

// The 3D view edits one layer at a time; the button over the viewer flips it.
// Showing both shells at once hid the layer underneath, so an L2 edit looked
// like it had painted nothing.
export const LAYER3D_ORDER = ['L1', 'L2'];

export function nextLayer3d(current) {
  return current === 'L1' ? 'L2' : 'L1';
}

// Which meshes the viewer shows for a layer choice. The overlay shell is only
// worth showing when the user is actually editing it.
export function layer3dMeshes(current) {
  return current === 'L2' ? ['L2'] : ['L1'];
}

// Right-click erases, left paints — right used to orbit. Shift still means erase,
// and the toolbar's 지우개 mode wins over both.
export function strokeValueForButton(button, { mode = 'paint', shift = false } = {}) {
  if (button === 2) return 0;
  if (shift || mode === 'erase') return 0;
  return 1;
}

// Brightness steps for the direct-pixel painter. These are percentages of the
// garment colour sampled from the photo, not fixed RGB: that is what makes one
// drawing work for every photo (the tint follows the photo, the shading does not).
export const PAINT_SHADES = [45, 70, 88, 100, 115, 135, 160, 190];

// 0 is the "not painted" sentinel in the asset, so a shade of exactly 0 is never
// offered. Clamp rather than reject: an out-of-range value from an old draft must
// not crash the editor.
export function clampPaintShade(value) {
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return 0;
  return Math.max(1, Math.min(255, Math.round(n)));
}

// Paint drives the mask bit under it:
//   * painting a cell turns the MASK on there (a pixel can never float outside
//     the silhouette), and
//   * erasing the pixel turns the mask OFF too (2026-12-03, owner request: the
//     eraser in shade mode used to clear only the shade, so removing a cell
//     meant switching shade mode off and erasing again).
export function paintCellWrites(maskOn, shade) {
  const value = clampPaintShade(shade);
  return { maskOn: value > 0, shade: value };
}

// Paint is stored PER LAYER: `entry.paint = { L1: {face: grid}, L2: {face: grid} }`.
// It used to be one grid per face shared by both layers, so a shade drawn on L1
// showed (and rendered) on the L2 cell at the same spot, and an L2 edit showed up
// in L1. Mirrors `attribute_masks.paint_layers` in Python.
const PAINT_LAYERS = ['L1', 'L2'];

export function paintIsLayered(paint) {
  if (!paint || typeof paint !== 'object') return false;
  const keys = Object.keys(paint);
  return keys.length > 0 && keys.every((k) => PAINT_LAYERS.includes(k));
}

// Per-layer view of an entry's paint, migrating the legacy flat form without
// mutating the entry: each painted cell goes to the layer whose mask is on there,
// preferring L1 when both are (painting switches the mask bit on in the layer
// that was painted, so that is the only evidence of where it was drawn).
export function paintLayersOf(entry) {
  const paint = entry && entry.paint;
  if (!paint || typeof paint !== 'object' || !Object.keys(paint).length) return {};
  if (paintIsLayered(paint)) return paint;
  const bit = (layer, face, u, v) => {
    const g = entry[layer] && entry[layer][face];
    return !!(g && g[v] && g[v][u]);
  };
  const out = {};
  for (const [face, grid] of Object.entries(paint)) {
    if (!Array.isArray(grid)) continue;
    const split = {};
    for (const layer of PAINT_LAYERS) split[layer] = grid.map((row) => (Array.isArray(row) ? row.map(() => 0) : []));
    const used = new Set();
    grid.forEach((row, v) => {
      if (!Array.isArray(row)) return;
      row.forEach((val, u) => {
        if (!val) return;
        const layer = bit('L2', face, u, v) && !bit('L1', face, u, v) ? 'L2' : 'L1';
        split[layer][v][u] = val;
        used.add(layer);
      });
    });
    for (const layer of used) {
      if (!out[layer]) out[layer] = {};
      out[layer][face] = split[layer];
    }
  }
  return out;
}

// Rewrite a legacy flat paint in place (write path / load). Returns the entry.
export function migratePaint(entry) {
  if (entry && entry.paint && !paintIsLayered(entry.paint)) {
    const layered = paintLayersOf(entry);
    if (Object.keys(layered).length) entry.paint = layered;
    else delete entry.paint;
  }
  return entry;
}

// Keys whose `paint` the renderer actually reads: hats, and since 2026-12-04
// the top and bottom garments (render.apply_garment_paint). Paint on any other
// key (hair) would show in the atlas but never render, and hair normalisation
// drops it on save, so the editor refuses it instead of storing invisible art.
export const PAINT_RENDERED_KEYS = ['headwear', 'top_garment', 'bottom_garment'];

export function paintIsRendered(key) {
  return PAINT_RENDERED_KEYS.includes(key);
}

// ---- 3D style-switch thumbnails --------------------------------------------
// Categories under the layer button, in display order. `key` is the attribute.
export const STYLE_CATEGORIES = [
  { key: 'hair_style', label: '헤어' },
  // One 모자 menu for both head coverings: hat values, then hood up/down/none
  // (owner request, 2026-12-03 - there was a separate 후드 button).
  { key: 'headwear', label: '모자', keys: ['headwear', 'hood'] },
  { key: 'top_garment', label: '상의' },
  { key: 'bottom_garment', label: '하의' },
  // 넥웨어 -> 목도리 (owner request 2026-12-04); the hidden 타이 is not listed.
  { key: 'neckwear', label: '넥웨어' },
  // 선글라스 (2026-12-04): head thumbnails seen from the front (thumbs.js VIEWS).
  { key: 'eyewear', label: '아이웨어', view: 'face' },
];

export function styleCatKeys(cat) {
  return (cat && cat.keys) || (cat ? [cat.key] : []);
}

// Server part list -> meshes to draw. Garment thumbnails arrive with every
// non-garment pixel already transparent (skin, hands, shoes), so no part is cut:
// the arms are whole boxes and only the sleeves are visible on them.
export function thumbMeshes(parts) {
  const set = new Set(parts || []);
  const meshes = [];
  if (set.has('head')) meshes.push('head');
  if (set.has('body')) meshes.push('body');
  if (set.has('arms')) meshes.push('r_arm', 'l_arm');
  if (set.has('legs')) meshes.push('r_leg', 'l_leg');
  return { meshes };
}

// --- pixel editor: overlay grid helpers (pure, so they are testable) ---------

export const OVERLAY_SIZE = 64;

export function emptyOverlayGrid(size = OVERLAY_SIZE) {
  return Array.from({ length: size }, () => Array(size).fill(null));
}

export function hexToRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
  if (!m) return [0, 0, 0];
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function rgbToHex(rgb) {
  return '#' + rgb.slice(0, 3).map((c) => Math.max(0, Math.min(255, c)).toString(16).padStart(2, '0')).join('');
}

// What a stroke writes at one cell: an [r,g,b,a] colour, or null to clear.
// `erase` and a falsy `value` both clear; the tool wins over the picker.
export function overlayCellFor(tool, color, value = 1) {
  if (tool === 'erase' || !value) return null;
  return [...hexToRgb(color), 255];
}

// True when the two cells are the same (both empty, or same colour).
export function sameOverlayCell(a, b) {
  if (!a && !b) return true;
  if (!a || !b) return false;
  return a.every((c, i) => c === b[i]);
}

// Whether a stroke may start. The mask editor needs a mask box under the cursor;
// the pixel editor paints the atlas directly and has no boxes.
export function strokeAllowed(mode, hasBox) {
  if (mode === 'pixel') return true;
  return Boolean(hasBox);
}

// A rendered face is not one flat colour: the renderer shades parts of it and
// multiplies every cell by a noise step (render.py NOISE_CELL_WEIGHTS: 1.00 on
// ~55% of cells, else 0.96 / 0.92 / 1.08). One measured cheek held 205,166,145
// (9 texels) beside 201,158,135 and 193,152,130. The eyedropper copied the one
// texel clicked, so the picked skin was often a little lighter or darker than
// the skin itself (2026-12-03). `baseTone` returns the face's main tone of the
// clicked colour: among the face's texels in the same colour family (each
// channel within ~-15%..+18%, channels moving together), the most frequent
// (ties: the closest to the clicked texel). Eyes, hair and outlines are other
// families and keep their own colour.
const NOISE_RATIO_MIN = 0.85;
const NOISE_RATIO_MAX = 1.18;
const NOISE_RATIO_SPREAD = 0.12;

export function isNoiseVariant(a, b) {
  const ratios = [];
  for (let i = 0; i < 3; i++) {
    if (a[i] < 16 || b[i] < 16) {
      // Dark channels: rounding dominates the ratio, compare absolutely.
      if (Math.abs(a[i] - b[i]) > 3) return false;
      continue;
    }
    const r = b[i] / a[i];
    if (r < NOISE_RATIO_MIN || r > NOISE_RATIO_MAX) return false;
    ratios.push(r);
  }
  return ratios.length === 0 || Math.max(...ratios) - Math.min(...ratios) <= NOISE_RATIO_SPREAD;
}

export function baseTone(target, pixels) {
  const counts = new Map();
  for (const p of pixels) {
    if (!isNoiseVariant(target, p)) continue;
    const k = `${p[0]},${p[1]},${p[2]}`;
    counts.set(k, (counts.get(k) || 0) + 1);
  }
  let best = [target[0], target[1], target[2]];
  let bestCount = 0;
  let bestDist = Infinity;
  for (const [k, n] of counts) {
    const c = k.split(',').map(Number);
    const d = Math.abs(c[0] - target[0]) + Math.abs(c[1] - target[1]) + Math.abs(c[2] - target[2]);
    if (n > bestCount || (n === bestCount && d < bestDist)) { best = c; bestCount = n; bestDist = d; }
  }
  return best;
}
