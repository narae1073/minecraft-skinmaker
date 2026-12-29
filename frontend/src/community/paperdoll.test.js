import { describe, expect, it } from 'vitest';
import { TEXTURE, blank, layout } from './compose';
import { paperDoll, patternNet } from './paperdoll';

const at = (d, x, y) => [...d.data.subarray((y * d.width + x) * 4, (y * d.width + x) * 4 + 4)];
const set = (img, x, y, c) => img.set(c, (y * TEXTURE + x) * 4);
const RED = [200, 30, 30, 255];
const BLUE = [30, 30, 200, 255];

function filled(model) {
  const img = blank();
  for (const part of ['head', 'body', 'r_arm', 'l_arm', 'r_leg', 'l_leg']) {
    const [x, y, w, h] = layout(model)[`${part}/0`].faces.front;
    for (let v = 0; v < h; v++) for (let u = 0; u < w; u++) set(img, x + u, y + v, RED);
  }
  return img;
}

describe('paperDoll', () => {
  it('draws the front inside a one texel white border', () => {
    const d = paperDoll(filled('classic'));
    expect([d.width, d.height]).toEqual([18, 34]);
    expect(at(d, 5, 1)).toEqual(RED); // head, top left
    expect(at(d, 4, 1)).toEqual([255, 255, 255, 255]);
    expect(at(d, 5, 0)).toEqual([255, 255, 255, 255]);
    expect(at(d, 0, 0)[3]).toBe(0);
    expect(at(d, 1, 9)).toEqual(RED); // classic arm reaches the edge
  });

  it('keeps slim arms three texels wide', () => {
    const d = paperDoll(filled('slim'), 'slim');
    expect(at(d, 1, 12)).toEqual([255, 255, 255, 255]);
    expect(at(d, 2, 12)).toEqual(RED);
    expect(at(d, 15, 12)).toEqual(RED);
    expect(at(d, 16, 12)).toEqual([255, 255, 255, 255]);
  });

  it('puts the outer layer on top', () => {
    const img = filled('classic');
    const [x, y] = layout()['head/1'].faces.front;
    set(img, x, y, BLUE);
    expect(at(paperDoll(img), 5, 1)).toEqual(BLUE);
  });
});

describe('patternNet', () => {
  it('unfolds the torso and one sleeve for a top', () => {
    const img = blank();
    const [bx, by] = layout()['body/0'].faces.front;
    const [ax, ay] = layout()['r_arm/1'].faces.front;
    set(img, bx, by, RED);
    set(img, ax, ay, BLUE);
    const net = patternNet(img, 'top');
    expect([net.width, net.height]).toEqual([40, 16]);
    expect(at(net, 4, 4)).toEqual(RED);
    expect(at(net, 24 + 4, 4)).toEqual(BLUE);
    expect(net.faces).toHaveLength(12);
  });

  it('uses the head for hair and one leg for shoes', () => {
    expect(patternNet(blank(), 'hair').width).toBe(32);
    expect(patternNet(blank(), 'shoes').width).toBe(16);
  });
});
