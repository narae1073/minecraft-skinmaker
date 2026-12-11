// The browser's copy of skinmaker/compose.py: stack outfit layers into one skin.
//
// An image is a Uint8ClampedArray of 64*64*4 RGBA bytes, row by row. Every
// texel is either opaque or empty, so stacking is "an opaque texel (alpha >=
// 128) overwrites": no blending, nothing to round differently from Python.
// tests/fixtures/compose_parity.json (written by scripts/make_compose_fixture.py)
// keeps this file and the Python module byte-identical.

export const TEXTURE = 64;
export const CATEGORIES = ['bottom', 'shoes', 'top', 'onepiece', 'hair', 'hat', 'accessory'];
export const DEFAULT_LAYERS = ['hair', 'top', 'bottom', 'shoes'];
export const MAX_ACCESSORIES = 3;
const ORDER = Object.fromEntries(CATEGORIES.map((c, i) => [c, i]));
const REPLACES = { onepiece: ['top', 'bottom'], hat: [], accessory: [] };
const ARM_PARTS = ['r_arm', 'l_arm'];

export function replacedBy(category) {
  return REPLACES[category] ?? [category];
}

export function blank() {
  return new Uint8ClampedArray(TEXTURE * TEXTURE * 4);
}

// ---- layout (skinmaker/format.py) ----------------------------------------------

const PARTS = ['head', 'body', 'r_arm', 'r_leg', 'l_arm', 'l_leg'];
const REGIONS = { head: [0, 0, 32, 16], body: [16, 16, 24, 16], r_arm: [40, 16, 16, 16],
  r_leg: [0, 16, 16, 16], l_leg: [16, 48, 16, 16], l_arm: [32, 48, 16, 16] };
const OVERLAY_REGIONS = { head: [32, 0, 32, 16], body: [16, 32, 24, 16], r_arm: [40, 32, 16, 16],
  r_leg: [0, 32, 16, 16], l_leg: [0, 48, 16, 16], l_arm: [48, 48, 16, 16] };

function cuboidFaces(x, y, w, h, d) {
  return { top: [x + d, y, w, d], bottom: [x + d + w, y, w, d], right: [x, y + d, d, h],
    front: [x + d, y + d, w, h], left: [x + d + w, y + d, d, h], back: [x + d + w + d, y + d, w, h] };
}

function limbFaces(x, y, w, h, d) {
  return { top: [x + d, y, w, d], bottom: [x + d + w, y, w, d], front: [x + d, y + d, w, h],
    right: [x + d + w, y + d, d, h], back: [x + d + w + d, y + d, w, h], left: [x, y + d, d, h] };
}

const LAYOUTS = {};

// {`${part}/${layer}`: {region: [x, y, w, h], faces: {name: [x, y, w, h]}}}
export function layout(model = 'classic') {
  if (!LAYOUTS[model]) {
    if (model !== 'classic' && model !== 'slim') throw new Error(`unknown model ${model}`);
    const armW = model === 'slim' ? 3 : 4;
    const boxes = { head: [8, 8, 8], body: [8, 12, 4], r_arm: [armW, 12, 4], r_leg: [4, 12, 4],
      l_arm: [armW, 12, 4], l_leg: [4, 12, 4] };
    const parts = {};
    for (const name of PARTS) {
      const [w, h, d] = boxes[name];
      [REGIONS, OVERLAY_REGIONS].forEach((table, layer) => {
        const [x, y] = table[name];
        const faces = name === 'head' || name === 'body' ? cuboidFaces(x, y, w, h, d) : limbFaces(x, y, w, h, d);
        parts[`${name}/${layer}`] = { region: table[name], faces };
      });
    }
    LAYOUTS[model] = parts;
  }
  return LAYOUTS[model];
}

const USED = {};

// 1 on every texel some face of this model reads.
export function usedMask(model = 'classic') {
  if (!USED[model]) {
    const mask = new Uint8Array(TEXTURE * TEXTURE);
    for (const part of Object.values(layout(model))) {
      for (const [x, y, w, h] of Object.values(part.faces)) {
        for (let v = 0; v < h; v++) mask.fill(1, (y + v) * TEXTURE + x, (y + v) * TEXTURE + x + w);
      }
    }
    USED[model] = mask;
  }
  return USED[model];
}

export function clearUnused(image, model = 'classic') {
  const mask = usedMask(model);
  const out = blank();
  for (let i = 0; i < mask.length; i++) {
    if (mask[i]) out.set(image.subarray(i * 4, i * 4 + 4), i * 4);
  }
  return out;
}

// ---- stacking --------------------------------------------------------------------

// layers: [{category, image}] in any order; sorted by category, stable within one.
export function stack(base, layers) {
  const out = new Uint8ClampedArray(base);
  const ranked = layers
    .map((layer, i) => ({ ...layer, i }))
    .sort((a, b) => (ORDER[a.category] ?? CATEGORIES.length) - (ORDER[b.category] ?? CATEGORIES.length) || a.i - b.i);
  for (const { image } of ranked) {
    for (let p = 0; p < image.length; p += 4) {
      if (image[p + 3] >= 128) out.set(image.subarray(p, p + 4), p);
    }
  }
  return out;
}

// ---- classic <-> slim --------------------------------------------------------------

export function armColumns(part, srcW, dstW) {
  const range = (a, b) => Array.from({ length: b - a }, (_, i) => a + i);
  if (srcW === dstW) return range(0, dstW);
  if (srcW > dstW) return part === 'r_arm' ? range(0, dstW) : range(srcW - dstW, srcW);
  const extra = Array(dstW - srcW);
  return part === 'r_arm' ? [...range(0, srcW), ...extra.fill(srcW - 1)] : [...extra.fill(0), ...range(0, srcW)];
}

export function convert(image, src, dst) {
  if (src === dst) return new Uint8ClampedArray(image);
  const s = layout(src);
  const d = layout(dst);
  const out = new Uint8ClampedArray(image);
  for (const part of ARM_PARTS) {
    for (const layer of [0, 1]) {
      const [x, y, w, h] = s[`${part}/${layer}`].region;
      for (let v = 0; v < h; v++) out.fill(0, ((y + v) * TEXTURE + x) * 4, ((y + v) * TEXTURE + x + w) * 4);
    }
  }
  for (const part of ARM_PARTS) {
    for (const layer of [0, 1]) {
      const key = `${part}/${layer}`;
      for (const [name, [sx, sy, sw]] of Object.entries(s[key].faces)) {
        const [dx, dy, dw, dh] = d[key].faces[name];
        const cols = armColumns(part, sw, dw);
        for (let v = 0; v < dh; v++) {
          for (let u = 0; u < dw; u++) {
            const from = ((sy + v) * TEXTURE + sx + cols[u]) * 4;
            out.set(image.subarray(from, from + 4), ((dy + v) * TEXTURE + dx + u) * 4);
          }
        }
      }
    }
  }
  return clearUnused(out, dst);
}

// ---- dressing a base ----------------------------------------------------------------

// base: {model, layers: {body, hair, top, bottom, shoes}}; items: [{category, image, model}]
export function dress(base, items) {
  const replaced = new Set(items.flatMap((item) => replacedBy(item.category)));
  const layers = DEFAULT_LAYERS.filter((name) => !replaced.has(name))
    .map((name) => ({ category: name, image: base.layers[name] }));
  for (const item of items) {
    layers.push({ category: item.category, image: convert(item.image, item.model, base.model) });
  }
  return clearUnused(stack(base.layers.body, layers), base.model);
}
