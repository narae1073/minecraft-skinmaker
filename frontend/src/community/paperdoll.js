// Flat drawings of a skin for the gallery page: the front of the character as a
// paper doll (cut out with a white border), and the unfolded net of one part,
// which is what a skin file really is: a sewing pattern.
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

// Which parts of the texture each kind of item is cut from.
const NETS = { hair: ['head'], hat: ['head'], top: ['body', 'r_arm'], bottom: ['r_leg'], shoes: ['r_leg'] };

// An item's own texels on the unfolded net of its parts, the outer layer over the
// inner one. ``faces`` are the pattern's cut lines: [x, y, w, h] in texels.
export function patternNet(image, category, model = 'classic') {
  const parts = layout(model);
  const names = NETS[category] || ['head'];
  const width = names.reduce((sum, n) => sum + parts[`${n}/0`].region[2], 0);
  const out = drawing(width, 16);
  const faces = [];
  let ox = 0;
  for (const name of names) {
    const [rx, ry, rw] = parts[`${name}/0`].region;
    for (const layer of [0, 1]) {
      const [lx, ly] = parts[`${name}/${layer}`].region;
      for (const [x, y, w, h] of Object.values(parts[`${name}/${layer}`].faces)) {
        if (layer === 0) faces.push([x - rx + ox, y - ry, w, h]);
        for (let v = 0; v < h; v++) for (let u = 0; u < w; u++) put(out, x - lx + ox + u, y - ly + v, image, x + u, y + v);
      }
    }
    ox += rw;
  }
  return { ...out, faces };
}
