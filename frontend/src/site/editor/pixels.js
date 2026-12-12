// Pure pixel operations for the outfit editor. An image is a 64x64 RGBA
// Uint8ClampedArray (see community/compose.js); a texel is addressed by its
// index i = y * 64 + x.

import { TEXTURE, layout, usedMask } from '../../community/compose';

const MIRROR_PART = { r_arm: 'l_arm', l_arm: 'r_arm', r_leg: 'l_leg', l_leg: 'r_leg' };
const MIRROR_FACE = { left: 'right', right: 'left' };

const TEXELS = {};

// For every used texel: {part, layer, face, u, v, rect}. Unused texels are absent.
export function texelMap(model = 'classic') {
  if (!TEXELS[model]) {
    const map = new Map();
    for (const [key, part] of Object.entries(layout(model))) {
      const [name, layer] = key.split('/');
      for (const [face, rect] of Object.entries(part.faces)) {
        const [x, y, w, h] = rect;
        for (let v = 0; v < h; v++) {
          for (let u = 0; u < w; u++) {
            map.set((y + v) * TEXTURE + x + u, { part: name, layer: Number(layer), face, u, v, rect });
          }
        }
      }
    }
    TEXELS[model] = map;
  }
  return TEXELS[model];
}

// The texel that mirrors i across the body's centre line (left/right swapped),
// matching how a symmetric skin is laid out: the right arm's front is the left
// arm's front reversed, the head's left side is its right side reversed.
export function mirrorIndex(model, i) {
  const t = texelMap(model).get(i);
  if (!t) return null;
  const part = MIRROR_PART[t.part] || t.part;
  const face = MIRROR_FACE[t.face] || t.face;
  const [x, y, w] = layout(model)[`${part}/${t.layer}`].faces[face];
  return (y + t.v) * TEXTURE + x + (w - 1 - t.u);
}

export function isUsed(model, i) {
  return usedMask(model)[i] === 1;
}

export function getPixel(image, i) {
  return [image[i * 4], image[i * 4 + 1], image[i * 4 + 2], image[i * 4 + 3]];
}

// ---- operations ---------------------------------------------------------------
// An op takes a texel's current [r, g, b, a] and returns the new value, or null
// to leave it alone. Shading and dyeing only touch painted texels.

const clamp = (v) => Math.max(0, Math.min(255, Math.round(v)));
export const luma = ([r, g, b]) => 0.299 * r + 0.587 * g + 0.114 * b;

// noise (0..1): each texel gets a slightly different brightness, the grain that
// makes cloth and hair read as a Minecraft texture instead of a flat fill.
export function jitter(rgb, noise = 0, rand = Math.random) {
  if (!noise) return rgb;
  const f = 1 + (rand() * 2 - 1) * noise;
  return rgb.map((c) => clamp(c * f));
}

export const setOp = (rgb, noise = 0) => () => [...jitter(rgb, noise), 255];
export const eraseOp = () => [0, 0, 0, 0];

// dir < 0 darkens a step, dir > 0 lightens a step.
export function shadeRgb(rgb, dir) {
  return dir < 0 ? rgb.map((c) => clamp(c * 0.85)) : rgb.map((c) => clamp(c + (255 - c) * 0.18));
}
export const shadeOp = (dir) => (px) => (px[3] < 128 ? null : [...shadeRgb(px.slice(0, 3), dir), 255]);

// Recolour while keeping the shading: every texel becomes the target colour,
// moved by how much brighter or darker it was than the drawing's average.
export function dyeRgb(rgb, target, ref) {
  const delta = luma(rgb) - ref;
  return target.map((c) => clamp(c + delta));
}
export const dyeOp = (target, ref) => (px) => (px[3] < 128 ? null : [...dyeRgb(px.slice(0, 3), target, ref), 255]);

// The average brightness of the painted texels (null when nothing is painted).
export function meanLuma(image) {
  let sum = 0;
  let n = 0;
  for (let p = 0; p < image.length; p += 4) {
    if (image[p + 3] < 128) continue;
    sum += luma([image[p], image[p + 1], image[p + 2]]);
    n += 1;
  }
  return n ? sum / n : null;
}

// The texels themselves plus their mirrors, without repeats.
export function withMirror(model, indices) {
  const out = new Set(indices);
  for (const i of indices) {
    const m = mirrorIndex(model, i);
    if (m !== null) out.add(m);
  }
  return [...out];
}

// Apply op to the texels (and their mirrors when asked). Unused texels are
// never touched. touched, a Set kept for one stroke, stops a drag from shading
// or re-graining a texel it already passed over. Returns true when something changed.
export function apply(image, model, indices, op, mirror = false, touched = null) {
  let changed = false;
  for (const t of mirror ? withMirror(model, indices) : indices) {
    if (!isUsed(model, t)) continue;
    if (touched) {
      if (touched.has(t)) continue;
      touched.add(t);
    }
    const next = op(getPixel(image, t));
    if (!next) continue;
    const p = t * 4;
    if (image[p] !== next[0] || image[p + 1] !== next[1] || image[p + 2] !== next[2] || image[p + 3] !== next[3]) {
      image.set(next, p);
      changed = true;
    }
  }
  return changed;
}

// Paint (rgba) or erase (null) texel i, and its mirror when asked.
export function paint(image, model, i, rgba, mirror = false) {
  return apply(image, model, [i], rgba ? setOp(rgba) : eraseOp, mirror);
}

// The square brush of `size` texels around i, kept inside i's face so a big
// brush never spills across a UV seam onto an unrelated part.
export function brush(model, i, size = 1) {
  const t = texelMap(model).get(i);
  if (!t) return [];
  const [fx, fy, fw, fh] = t.rect;
  const x = i % TEXTURE;
  const y = Math.floor(i / TEXTURE);
  const lo = -Math.floor((size - 1) / 2);
  const out = [];
  for (let dy = lo; dy < lo + size; dy++) {
    for (let dx = lo; dx < lo + size; dx++) {
      const nx = x + dx;
      const ny = y + dy;
      if (nx >= fx && nx < fx + fw && ny >= fy && ny < fy + fh) out.push(ny * TEXTURE + nx);
    }
  }
  return out;
}

// What a click at i would change: the brush, mirrored when asked.
export function footprint(model, i, size = 1, mirror = false) {
  const b = brush(model, i, size);
  return mirror ? withMirror(model, b) : b;
}

// A copy of the image with the texels under the cursor marked: dark texels
// lighten, light ones darken, empty ones turn a pale grey, so the mark shows on any colour.
export function highlight(image, indices) {
  if (!indices?.length) return image;
  const out = new Uint8ClampedArray(image);
  for (const i of indices) {
    const p = i * 4;
    if (out[p + 3] < 128) {
      out.set([235, 235, 235, 255], p);
      continue;
    }
    const light = luma([out[p], out[p + 1], out[p + 2]]) > 140;
    for (let c = 0; c < 3; c++) out[p + c] = light ? out[p + c] * 0.45 : out[p + c] + (255 - out[p + c]) * 0.55;
  }
  return out;
}

// Dye every painted texel of the drawing (see dyeRgb).
export function dyeAll(image, model, target) {
  const ref = meanLuma(image);
  if (ref === null) return false;
  return apply(image, model, [...texelMap(model).keys()], dyeOp(target, ref));
}

// Texels on the straight line between two atlas points (Bresenham), so a fast
// drag leaves no gaps.
export function line(x0, y0, x1, y1) {
  const out = [];
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  let x = x0;
  let y = y0;
  for (;;) {
    out.push(y * TEXTURE + x);
    if (x === x1 && y === y1) break;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x += sx; }
    if (e2 <= dx) { err += dx; y += sy; }
  }
  return out;
}

// The texels connected to i inside its face that have i's exact colour
// (transparent counts as a colour).
export function fillRegion(image, model, i) {
  const start = texelMap(model).get(i);
  if (!start) return [];
  const [fx, fy, fw, fh] = start.rect;
  const target = getPixel(image, i).join(',');
  const seen = new Set([i]);
  const queue = [i];
  const region = [];
  while (queue.length) {
    const cur = queue.pop();
    region.push(cur);
    const x = cur % TEXTURE;
    const y = Math.floor(cur / TEXTURE);
    for (const [nx, ny] of [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]]) {
      if (nx < fx || nx >= fx + fw || ny < fy || ny >= fy + fh) continue;
      const n = ny * TEXTURE + nx;
      if (seen.has(n)) continue;
      seen.add(n);
      if (getPixel(image, n).join(',') === target) queue.push(n);
    }
  }
  return region;
}

// Flood fill within one face with a colour (rgb), nothing (null) or an op.
// Mirrored when asked.
export function fill(image, model, i, what, mirror = false) {
  const op = typeof what === 'function' ? what : what ? setOp(what) : eraseOp;
  return apply(image, model, fillRegion(image, model, i), op, mirror);
}

export function isEmpty(image) {
  for (let p = 3; p < image.length; p += 4) if (image[p] >= 128) return false;
  return true;
}

// Undo/redo of whole-image snapshots (16 KB each), one per stroke.
export class History {
  constructor(limit = 60) {
    this.limit = limit;
    this.undoStack = [];
    this.redoStack = [];
  }

  push(snapshot) {
    this.undoStack.push(new Uint8ClampedArray(snapshot));
    if (this.undoStack.length > this.limit) this.undoStack.shift();
    this.redoStack = [];
  }

  undo(current) {
    if (!this.undoStack.length) return null;
    this.redoStack.push(new Uint8ClampedArray(current));
    return this.undoStack.pop();
  }

  redo(current) {
    if (!this.redoStack.length) return null;
    this.undoStack.push(new Uint8ClampedArray(current));
    return this.redoStack.pop();
  }

  get canUndo() { return this.undoStack.length > 0; }

  get canRedo() { return this.redoStack.length > 0; }
}

export function hexToRgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function rgbToHex([r, g, b]) {
  return `#${[r, g, b].map((c) => c.toString(16).padStart(2, '0')).join('')}`;
}

// The texel under a 3D ray hit (uv as three.js reports it, flipY textures). A
// hit right on an edge can round into the next face, so the result is clamped
// into the face of this part that contains it, or the nearest one.
export function texelFromUV(model, part, layer, uv) {
  const x = Math.floor(uv.x * TEXTURE);
  const y = Math.floor((1 - uv.y) * TEXTURE);
  let best = null;
  for (const [fx, fy, fw, fh] of Object.values(layout(model)[`${part}/${layer}`].faces)) {
    const cx = Math.min(Math.max(x, fx), fx + fw - 1);
    const cy = Math.min(Math.max(y, fy), fy + fh - 1);
    const d = Math.abs(cx - x) + Math.abs(cy - y);
    if (!best || d < best.d) best = { d, i: cy * TEXTURE + cx };
  }
  return best.i;
}
