// What the editor shows: the base character (optionally wearing one of my
// looks) with the drawing in its category's place.
import { DEFAULT_LAYERS, blank, dress, replacedBy } from '../../community/compose';

const DIM_TO = [243, 245, 249];

// others: 'show' | 'dim' | 'hide'. Returns {full, shown}: full is the true
// composite (the eyedropper reads it), shown has everything that is not the
// drawing faded when others === 'dim'.
export function compose({ base, look, category, drawing, others = 'show' }) {
  const dropped = new Set(replacedBy(category));
  const layers = { ...base.layers };
  for (const name of DEFAULT_LAYERS) {
    if (others === 'hide' || dropped.has(name)) layers[name] = blank();
  }
  // Items of the look that would fight the drawing for its place.
  const conflicts = new Set(dropped);
  if (category !== 'accessory') conflicts.add(category);
  if (category === 'top' || category === 'bottom') conflicts.add('onepiece');
  const items = others === 'hide' || !look ? [] : look.items.filter((it) => !conflicts.has(it.category));
  const full = dress({ model: base.model, layers }, [...items, { category, image: drawing, model: base.model }]);
  if (others !== 'dim') return { full, shown: full };
  const shown = new Uint8ClampedArray(full);
  for (let p = 0; p < shown.length; p += 4) {
    const own = drawing[p + 3] >= 128 && drawing[p] === full[p] && drawing[p + 1] === full[p + 1]
      && drawing[p + 2] === full[p + 2];
    if (own || shown[p + 3] < 128) continue;
    for (let c = 0; c < 3; c++) shown[p + c] = Math.round(shown[p + c] * 0.4 + DIM_TO[c] * 0.6);
  }
  return { full, shown };
}

// Where a new item of this category starts: the base's own layer for it
// (a one-piece starts from the top and the bottom together), else empty.
export function startingLayer(base, category) {
  const names = category === 'onepiece' ? ['bottom', 'top'] : DEFAULT_LAYERS.includes(category) ? [category] : [];
  const out = blank();
  for (const name of names) {
    const layer = base.layers[name];
    for (let p = 0; p < out.length; p += 4) if (layer[p + 3] >= 128) out.set(layer.subarray(p, p + 4), p);
  }
  return out;
}
