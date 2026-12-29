// The front of a dressed skin as a flat paper doll with a white border, for the
// first page.
//
// Images are RGBA arrays like in compose.js; a drawing is {width, height, data}.
import { TEXTURE, layout } from './compose';

// [part, x, y] of every front face on a 16x32 sheet (skinmaker/compose.py _view_cells).
function frontCells(model) {
  const arm = model === 'slim' ? 3 : 4;
  return [['head', 4, 0], ['r_arm', 4 - arm, 8], ['body', 4, 8], ['l_arm', 12, 8], ['r_leg', 4, 20], ['l_leg', 8, 20]];
}

function drawing(width, height) {
  return { width, height, data: new Uint8ClampedArray(width * height * 4) };
}

function put(out, x, y, image, sx, sy) {
  const from = (sy * TEXTURE + sx) * 4;
  if (image[from + 3] < 128) return;
  out.data.set(image.subarray(from, from + 4), (y * out.width + x) * 4);
}

// The front of a dressed skin, outer layer over inner, with a one texel white
// border all round: 18x34.
export function paperDoll(skin, model = 'classic') {
  const parts = layout(model);
  const out = drawing(18, 34);
  for (const layer of [0, 1]) {
    for (const [part, ox, oy] of frontCells(model)) {
      const [fx, fy, w, h] = parts[`${part}/${layer}`].faces.front;
      for (let v = 0; v < h; v++) for (let u = 0; u < w; u++) put(out, ox + u + 1, oy + v + 1, skin, fx + u, fy + v);
    }
  }
  const solid = (x, y) => x >= 0 && y >= 0 && x < 18 && y < 34 && out.data[(y * 18 + x) * 4 + 3] === 255;
  const border = [];
  for (let y = 0; y < 34; y++) {
    for (let x = 0; x < 18; x++) {
      if (solid(x, y)) continue;
      let near = false;
      for (let dy = -1; dy <= 1 && !near; dy++) for (let dx = -1; dx <= 1 && !near; dx++) near = solid(x + dx, y + dy);
      if (near) border.push((y * 18 + x) * 4);
    }
  }
  for (const i of border) out.data.set([255, 255, 255, 255], i);
  return out;
}
