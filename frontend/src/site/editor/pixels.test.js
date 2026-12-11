import { describe, expect, it } from 'vitest';
import { blank, layout } from '../../community/compose';
import { History, fill, getPixel, isEmpty, line, mirrorIndex, paint, texelMap } from './pixels';

const at = (x, y) => y * 64 + x;
const RED = [200, 0, 0];

describe('editor pixels', () => {
  it('maps every used texel to its face', () => {
    const t = texelMap('classic').get(at(8, 8));
    expect(t).toMatchObject({ part: 'head', layer: 0, face: 'front', u: 0, v: 0 });
    expect(texelMap('classic').get(at(0, 0))).toBeUndefined();
  });

  it.each(['classic', 'slim'])('mirrors across the centre line (%s)', (model) => {
    // head front: column 0 <-> column 7
    expect(mirrorIndex(model, at(8, 8))).toBe(at(15, 8));
    // head right side <-> head left side, reversed
    expect(mirrorIndex(model, at(0, 8))).toBe(at(23, 8));
    // right arm front <-> left arm front, reversed; mirroring twice is identity
    const f = layout(model)['r_arm/0'].faces.front;
    const g = layout(model)['l_arm/0'].faces.front;
    expect(mirrorIndex(model, at(f[0], f[1]))).toBe(at(g[0] + g[2] - 1, g[1]));
    for (const i of texelMap(model).keys()) expect(mirrorIndex(model, mirrorIndex(model, i))).toBe(i);
  });

  it('paints only used texels, with an optional mirror', () => {
    const img = blank();
    expect(paint(img, 'classic', at(0, 0), RED)).toBe(false);
    expect(paint(img, 'classic', at(8, 8), RED, true)).toBe(true);
    expect(getPixel(img, at(8, 8))).toEqual([200, 0, 0, 255]);
    expect(getPixel(img, at(15, 8))).toEqual([200, 0, 0, 255]);
    expect(paint(img, 'classic', at(8, 8), null)).toBe(true);
    expect(getPixel(img, at(8, 8))).toEqual([0, 0, 0, 0]);
  });

  it('draws a gapless line', () => {
    expect(line(0, 0, 3, 1)).toEqual([at(0, 0), at(1, 0), at(2, 1), at(3, 1)]);
    expect(line(5, 5, 5, 5)).toEqual([at(5, 5)]);
  });

  it('fills a region inside one face only', () => {
    const img = blank();
    expect(fill(img, 'classic', at(8, 8), RED)).toBe(true);
    let painted = 0;
    for (let i = 0; i < 4096; i++) if (img[i * 4 + 3]) painted++;
    expect(painted).toBe(64);                              // the 8x8 head front, nothing else
    expect(getPixel(img, at(7, 8))).toEqual([0, 0, 0, 0]); // the head's right side is untouched
    expect(isEmpty(img)).toBe(false);
  });

  it('undoes and redoes whole strokes', () => {
    const h = new History(2);
    const a = blank();
    const b = blank(); b[3] = 255;
    h.push(a);
    expect(h.undo(b)).toEqual(a);
    expect(h.redo(a)).toEqual(b);
    h.push(a); h.push(a); h.push(a);
    expect(h.undoStack.length).toBe(2);
  });
});

describe('editor scene', async () => {
  const { compose, startingLayer } = await import('./scene');
  const solid = (rgb) => { const a = blank(); for (let i = 0; i < 4096; i++) a.set([...rgb, 255], i * 4); return a; };
  const base = { model: 'classic', layers: {
    body: solid([10, 10, 10]), hair: solid([20, 20, 20]), top: solid([30, 30, 30]),
    bottom: solid([40, 40, 40]), shoes: solid([50, 50, 50]) } };
  const head = at(8, 8);

  it('drops the default layer the drawing replaces', () => {
    const drawing = blank();
    const { full } = compose({ base, category: 'hair', drawing });
    expect(getPixel(full, head)).toEqual([30, 30, 30, 255]);   // the top is now the highest layer
    const hidden = compose({ base, category: 'hair', drawing, others: 'hide' }).full;
    expect(getPixel(hidden, head)).toEqual([10, 10, 10, 255]); // only the body
  });

  it('dims everything but the drawing', () => {
    const drawing = blank();
    drawing.set([200, 0, 0, 255], head * 4);
    const { full, shown } = compose({ base, category: 'accessory', drawing, others: 'dim' });
    expect(getPixel(full, head)).toEqual([200, 0, 0, 255]);
    expect(getPixel(shown, head)).toEqual([200, 0, 0, 255]);
    expect(getPixel(shown, at(9, 8))[0]).toBeGreaterThan(100);
  });

  it('drops look items that fight the drawing for its place', () => {
    const dressItem = { category: 'onepiece', model: 'classic', image: solid([99, 0, 99]) };
    const look = { items: [dressItem] };
    const { full } = compose({ base, look, category: 'top', drawing: blank(), others: 'hide' });
    expect(getPixel(full, head)).toEqual([10, 10, 10, 255]);
    // editing hair keeps the look's one-piece (and the one-piece drops the default top)
    const kept = compose({ base, look, category: 'hair', drawing: blank() }).full;
    expect(getPixel(kept, head)).toEqual([99, 0, 99, 255]);
  });

  it('starts a category from the base layer for it', () => {
    expect(getPixel(startingLayer(base, 'hair'), head)).toEqual([20, 20, 20, 255]);
    expect(getPixel(startingLayer(base, 'onepiece'), head)).toEqual([30, 30, 30, 255]);
    expect(isEmpty(startingLayer(base, 'hat'))).toBe(true);
  });
});
