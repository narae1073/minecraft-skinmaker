// Pure helpers for the 2D atlas editor. Nothing here touches the DOM except
// drawAtlas(), which only uses the 2D context it is given.

export const ATLAS = 64;

// L1 = base layer, L2 = overlay layer. Distinct hatch direction AND colour so
// the layer you are painting on is obvious even at a glance.
export const LAYER_STYLE = {
  L1: { base: '#1d2a44', line: '#1d4ed8', tint: 'rgba(29, 78, 216, 0.22)', hatch: 'backslash',
        label: '#7fb0ff' },
  L2: { base: '#3a2414', line: '#c2410c', tint: 'rgba(194, 65, 12, 0.22)', hatch: 'slash',
        label: '#f0a060' },
};

// Dimmed boxes (no mask pixels) are drawn at this alpha; masked boxes at 1.
export const DIM_ALPHA = 0.35;

// Over the base skin, empty boxes are veiled with this so masked boxes stand out.
export const EMPTY_VEIL = 'rgba(23, 19, 15, 0.62)';

// Painted cells are drawn as greyscale (the asset stores brightness only; the
// hue is chosen at render time). A dark cell can sit close to the atlas
// background, so every painted cell also gets a HORIZONTAL stripe: the mask keeps
// its diagonal hatch and the two overlap, which is what tells a painted cell
// apart from a plain masked one at any brightness.
export const PAINT_STRIPE_STEP = 5;  // one stripe every N px; 2 read as solid at 8x

export function paintLuma(shade) {
  const pct = Number(shade) || 0;
  return Math.max(0, Math.min(255, Math.round(pct * 1.3)));
}

// RGB for a painted cell. With `true` the atlas previews the finished look by
// tinting with the photo's garment colour; the asset itself stores no colour.
export function paintColor(shade, garment = null) {
  const luma = paintLuma(shade);
  if (!garment) return `rgb(${luma}, ${luma}, ${luma})`;
  const f = luma / 255;
  const r = Math.round(garment[0] * f);
  const g = Math.round(garment[1] * f);
  const b = Math.round(garment[2] * f);
  return `rgb(${r}, ${g}, ${b})`;
}

// One box per (layer, face): the face rectangle inside the 64x64 atlas.
// `subFaces` lists faces that have a per-model (slim) grid; those boxes carry
// sub: 'slim' so reads and writes go to the slim override.
export function buildBoxes(rects, subFaces = null) {
  const subs = new Set(subFaces || []);
  const boxes = [];
  for (const layer of ['L1', 'L2']) {
    for (const [face, [x, y, w, h]] of Object.entries((rects && rects[layer]) || {})) {
      const box = { layer, face, x, y, w, h };
      if (subs.has(face)) box.sub = 'slim';
      boxes.push(box);
    }
  }
  return boxes;
}

export function boxAt(boxes, u, v) {
  return boxes.find((b) => u >= b.x && u < b.x + b.w && v >= b.y && v < b.y + b.h) || null;
}

export function gridHasMask(grid) {
  return !!grid && grid.some((row) => row.some(Boolean));
}

export function boxAlpha(hasMask) {
  return hasMask ? 1 : DIM_ALPHA;
}

// All texels on the line from (x0,y0) to (x1,y1), inclusive. Used so a fast
// mouse stroke leaves no gaps between pointer samples.
export function bresenham(x0, y0, x1, y1) {
  const pts = [];
  const dx = Math.abs(x1 - x0);
  const sx = x0 < x1 ? 1 : -1;
  const dy = -Math.abs(y1 - y0);
  const sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  let x = x0;
  let y = y0;
  for (;;) {
    pts.push([x, y]);
    if (x === x1 && y === y1) break;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x += sx; }
    if (e2 <= dx) { err += dx; y += sy; }
  }
  return pts;
}

// Screen pixel -> texel, or null when outside the atlas.
export function texelAt(clientX, clientY, rect, zoom) {
  const u = Math.floor((clientX - rect.left) / zoom);
  const v = Math.floor((clientY - rect.top) / zoom);
  if (u < 0 || v < 0 || u >= ATLAS || v >= ATLAS) return null;
  return { u, v };
}

// Cells covered by a square brush of `size` centred on (u, v), clipped to the
// box's w×h. Even sizes anchor at (u, v) toward the bottom-right so the texel
// under the cursor is always painted. Returned in row-major order.
export function brushCells(u, v, size, w, h) {
  const n = Math.max(1, Math.floor(Number(size) || 1));
  const start = -Math.floor((n - 1) / 2);
  const end = start + n - 1;
  const cells = [];
  for (let dv = start; dv <= end; dv++) {
    for (let du = start; du <= end; du++) {
      const x = u + du;
      const y = v + dv;
      if (x < 0 || y < 0 || x >= w || y >= h) continue;
      cells.push([x, y]);
    }
  }
  return cells;
}

// Draw the atlas. `cellOn(box, u, v)` and `hasMaskFor(box)` read the current
// mask; `opts.activeBox`, `opts.hover` and `opts.base` are optional.
export function drawAtlas(ctx, opts) {
  const { boxes, zoom, cellOn, hasMaskFor, paintAt, garmentAt, overlayAt, activeBox, hover, base, brush } = opts;
  const size = ATLAS * zoom;
  ctx.clearRect(0, 0, size, size);
  ctx.fillStyle = '#17130f';
  ctx.fillRect(0, 0, size, size);

  // 1. Background. With a base skin: the real output pixels, with empty boxes
  // veiled. Without: the palette, masked boxes bright and empty boxes dimmed.
  if (base) {
    ctx.drawImage(base, 0, 0, size, size);
    ctx.fillStyle = EMPTY_VEIL;
    for (const b of boxes) {
      if (!hasMaskFor(b)) ctx.fillRect(b.x * zoom, b.y * zoom, b.w * zoom, b.h * zoom);
    }
  } else {
    for (const b of boxes) {
      ctx.globalAlpha = boxAlpha(hasMaskFor(b));
      ctx.fillStyle = LAYER_STYLE[b.layer].base;
      ctx.fillRect(b.x * zoom, b.y * zoom, b.w * zoom, b.h * zoom);
    }
    ctx.globalAlpha = 1;
  }

  // 2. Masked texels: tint plus hatch in the layer's own direction/colour.
  const lineWidth = Math.max(1, zoom / 8);
  for (const b of boxes) {
    const style = LAYER_STYLE[b.layer];
    ctx.fillStyle = style.tint;
    ctx.strokeStyle = style.line;
    ctx.lineWidth = lineWidth;
    const painted = [];
    ctx.beginPath();
    for (let v = 0; v < b.h; v++) {
      for (let u = 0; u < b.w; u++) {
        if (!cellOn(b, u, v)) continue;
        const x0 = (b.x + u) * zoom;
        const y0 = (b.y + v) * zoom;
        const shade = paintAt ? paintAt(b, u, v) : 0;
        if (shade) {
          // Hand-painted cell: the drawing IS the content, so show it in the
          // preview colour and let the layer hatch stay on top so it still reads
          // as a mask cell. The horizontal stripes are added after the hatch.
          ctx.fillStyle = paintColor(shade, garmentAt ? garmentAt() : null);
          ctx.fillRect(x0, y0, zoom, zoom);
          ctx.fillStyle = style.tint;
          ctx.fillRect(x0, y0, zoom, zoom);
          painted.push([x0, y0, shade]);
        } else {
          ctx.fillRect(x0, y0, zoom, zoom);
        }
        if (style.hatch === 'backslash') {
          ctx.moveTo(x0, y0); ctx.lineTo(x0 + zoom, y0 + zoom);
        } else {
          ctx.moveTo(x0 + zoom, y0); ctx.lineTo(x0, y0 + zoom);
        }
      }
    }
    ctx.stroke();
    // Horizontal stripes over the painted cells. Drawn after the hatch on
    // purpose: the two patterns overlapping is the readable signal, and it works
    // at any brightness because the stripe colour flips against the fill.
    if (painted.length) {
      const step = PAINT_STRIPE_STEP;
      ctx.save();
      for (const [x0, y0, shade] of painted) {
        const luma = paintLuma(shade);
        ctx.fillStyle = luma > 140 ? 'rgba(0, 0, 0, 0.55)' : 'rgba(244, 240, 232, 0.85)';
        for (let dy = 0; dy < zoom; dy += step) ctx.fillRect(x0, y0 + dy, zoom, 1);
      }
      ctx.restore();
    }
  }

  // 2b. The pixel editor's drawing layer, on top of everything: the renderer
  // applies it last, so the atlas must show it last too or the preview lies.
  if (overlayAt) {
    for (let y = 0; y < 64; y++) {
      for (let x = 0; x < 64; x++) {
        const cell = overlayAt(x, y);
        if (!cell) continue;
        const [r, g, b, a] = cell;
        ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${Math.max(0, Math.min(255, a)) / 255})`;
        ctx.fillRect(x * zoom, y * zoom, zoom, zoom);
      }
    }
  }

  // 3. Texel grid (only when zoomed in enough to be useful).
  if (zoom >= 6) {
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.12)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const b of boxes) {
      for (let u = 0; u <= b.w; u++) {
        const x = (b.x + u) * zoom + 0.5;
        ctx.moveTo(x, b.y * zoom); ctx.lineTo(x, (b.y + b.h) * zoom);
      }
      for (let v = 0; v <= b.h; v++) {
        const y = (b.y + v) * zoom + 0.5;
        ctx.moveTo(b.x * zoom, y); ctx.lineTo((b.x + b.w) * zoom, y);
      }
    }
    ctx.stroke();
  }

  // 4. Box outlines, then the active box on top.
  ctx.strokeStyle = 'rgba(244, 240, 232, 0.35)';
  ctx.lineWidth = 1;
  for (const b of boxes) ctx.strokeRect(b.x * zoom + 0.5, b.y * zoom + 0.5, b.w * zoom - 1, b.h * zoom - 1);
  if (activeBox) {
    ctx.strokeStyle = '#f5d442';
    ctx.lineWidth = 2;
    ctx.strokeRect(activeBox.x * zoom + 1, activeBox.y * zoom + 1, activeBox.w * zoom - 2, activeBox.h * zoom - 2);
  }

  // 5. Labels when zoomed in enough to read them. Coloured per layer so the
  // L1/L2 identity of a box is readable at a glance, matching the legend.
  if (zoom >= 7) {
    ctx.font = `${Math.min(11, Math.max(8, zoom))}px "NeoDunggeunmo", system-ui, sans-serif`;
    ctx.textBaseline = 'top';
    for (const b of boxes) {
      ctx.fillStyle = LAYER_STYLE[b.layer].label;
      const label = b.face.split('.', 2)[1];
      ctx.fillText(label, b.x * zoom + 2, b.y * zoom + 2, Math.max(1, b.w * zoom - 4));
    }
  }

  // 6. Hover cursor. With a larger brush, outline the whole footprint.
  if (hover) {
    const hoverBox = boxAt(boxes, hover.u, hover.v);
    const cells = hoverBox
      ? brushCells(hover.u - hoverBox.x, hover.v - hoverBox.y, brush || 1, hoverBox.w, hoverBox.h)
          .map(([u, v]) => [u + hoverBox.x, v + hoverBox.y])
      : [[hover.u, hover.v]];
    ctx.strokeStyle = '#f5d442';
    ctx.lineWidth = 2;
    for (const [u, v] of cells) ctx.strokeRect(u * zoom + 1, v * zoom + 1, zoom - 2, zoom - 2);
    ctx.strokeStyle = '#0b0907';
    ctx.lineWidth = 1;
    for (const [u, v] of cells) ctx.strokeRect(u * zoom + 0.5, v * zoom + 0.5, zoom - 1, zoom - 1);
  }
}
