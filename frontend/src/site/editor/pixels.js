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

// Paint (rgba) or erase (null) texel i, and its mirror when asked. Unused
// texels are never touched. Returns true when something changed.
export function paint(image, model, i, rgba, mirror = false) {
  let changed = false;
  const targets = [i];
  if (mirror) {
    const m = mirrorIndex(model, i);
    if (m !== null && m !== i) targets.push(m);
  }
  const value = rgba ? [rgba[0], rgba[1], rgba[2], 255] : [0, 0, 0, 0];
  for (const t of targets) {
    if (!isUsed(model, t)) continue;
    const p = t * 4;
    if (image[p] !== value[0] || image[p + 1] !== value[1] || image[p + 2] !== value[2] || image[p + 3] !== value[3]) {
      image.set(value, p);
      changed = true;
    }
  }
  return changed;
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

// Flood fill within one face: every texel connected to i with the same colour
// (transparent counts as a colour) becomes rgba (or is erased). Mirrored when asked.
export function fill(image, model, i, rgba, mirror = false) {
  const map = texelMap(model);
  const start = map.get(i);
  if (!start) return false;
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
  let changed = false;
  for (const t of region) changed = paint(image, model, t, rgba, mirror) || changed;
  return changed;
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
