import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import {
  armColumns, blank, clearUnused, convert, dress, layout, replacedBy, stack,
} from './compose';

// Python's answers (scripts/make_compose_fixture.py): the browser must match them byte for byte.
const fixture = JSON.parse(readFileSync(new URL('../../../tests/fixtures/compose_parity.json', import.meta.url)));

function image(pixels) {
  const out = blank();
  for (const [x, y, r, g, b, a] of pixels) out.set([r, g, b, a], (y * 64 + x) * 4);
  return out;
}

const sha = (bytes) => createHash('sha256').update(bytes).digest('hex');
const images = Object.fromEntries(Object.entries(fixture.images).map(([k, v]) => [k, image(v)]));

function base(model) {
  const { body, hair, top, bottom, shoes } = images;
  return { model, layers: { body, hair, top, bottom, shoes } };
}

describe('compose.js matches skinmaker/compose.py', () => {
  it('has the same face rects for both models', () => {
    for (const model of ['classic', 'slim']) {
      const faces = {};
      for (const [key, part] of Object.entries(layout(model))) {
        for (const [name, rect] of Object.entries(part.faces)) faces[`${key}/${name}`] = rect;
      }
      expect(faces).toEqual(fixture.faces[model]);
    }
  });

  it.each(fixture.cases.map((c) => [c.name, c]))('dresses a base: %s', (_name, c) => {
    const items = c.items.map((item) => ({ ...item, image: images[item.image] }));
    expect(sha(dress(base(c.model), items))).toBe(c.sha256);
  });

  it.each(fixture.converts.map((c) => [`${c.image} ${c.src}->${c.dst}`, c]))('converts arms: %s', (_n, c) => {
    expect(sha(convert(images[c.image], c.src, c.dst))).toBe(c.sha256);
  });

  it('clears the same unused texels', () => {
    for (const model of ['classic', 'slim']) {
      expect(sha(clearUnused(images.item1, model))).toBe(fixture.clear_unused[model]);
    }
  });
});

describe('compose rules', () => {
  it('replaces the default layer of the worn category', () => {
    expect(replacedBy('hair')).toEqual(['hair']);
    expect(replacedBy('onepiece')).toEqual(['top', 'bottom']);
    expect(replacedBy('hat')).toEqual([]);
  });

  it('stacks by category, not by the order given', () => {
    const red = blank();
    red.set([255, 0, 0, 255], 0);
    const blue = blank();
    blue.set([0, 0, 255, 255], 0);
    const out = stack(blank(), [{ category: 'hat', image: red }, { category: 'hair', image: blue }]);
    expect([...out.subarray(0, 4)]).toEqual([255, 0, 0, 255]);
  });

  it('maps arm columns like the Python rule', () => {
    expect(armColumns('r_arm', 4, 3)).toEqual([0, 1, 2]);
    expect(armColumns('l_arm', 4, 3)).toEqual([1, 2, 3]);
    expect(armColumns('r_arm', 3, 4)).toEqual([0, 1, 2, 2]);
    expect(armColumns('l_arm', 3, 4)).toEqual([0, 0, 1, 2]);
  });
});
