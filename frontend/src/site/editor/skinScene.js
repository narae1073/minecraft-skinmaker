// The skin editor's picture: the photo skin with the drawing on top, and the
// drawing as the 64x64 grid the job stores (null | [r, g, b, a] per texel).

const DIM_TO = [243, 245, 249];

export function gridToImage(grid) {
  const out = new Uint8ClampedArray(64 * 64 * 4);
  (grid || []).forEach((row, y) => (row || []).forEach((cell, x) => {
    if (Array.isArray(cell) && cell.length === 4 && cell[3] >= 128) out.set([cell[0], cell[1], cell[2], 255], (y * 64 + x) * 4);
  }));
  return out;
}

// null when nothing is drawn (the server then drops the layer).
export function imageToGrid(image) {
  let any = false;
  const grid = [];
  for (let y = 0; y < 64; y++) {
    const row = [];
    for (let x = 0; x < 64; x++) {
      const p = (y * 64 + x) * 4;
      if (image[p + 3] >= 128) {
        row.push([image[p], image[p + 1], image[p + 2], 255]);
        any = true;
      } else row.push(null);
    }
    grid.push(row);
  }
  return any ? grid : null;
}

// The drawing stamped on the photo skin; `shown` fades or drops the photo skin.
export function skinScene(base, drawing, others) {
  const full = new Uint8ClampedArray(base);
  for (let p = 0; p < full.length; p += 4) if (drawing[p + 3] >= 128) full.set(drawing.subarray(p, p + 4), p);
  if (others === 'show') return { full, shown: full };
  const shown = new Uint8ClampedArray(full);
  for (let p = 0; p < shown.length; p += 4) {
    if (drawing[p + 3] >= 128 || shown[p + 3] < 128) continue;
    if (others === 'hide') shown[p + 3] = 0;
    else for (let c = 0; c < 3; c++) shown[p + c] = Math.round(shown[p + c] * 0.4 + DIM_TO[c] * 0.6);
  }
  return { full, shown };
}

