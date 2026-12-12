import { useEffect, useRef, useState } from 'react';
import { TEXTURE, layout, usedMask } from '../../community/compose';
import { line } from './pixels';

const SCALE = 8;
const SIZE = TEXTURE * SCALE;

// The flat 64x64 skin, drawn 8x. Every texel a face reads is paintable; the
// gaps between faces are shaded and refuse paint. Outer-layer (L2) texels that
// are still empty show a blue-tinted checker, so the two layers stay apart.
// cursor(i) -> the texels a click at i would change (outlined under the mouse);
// the right button picks the colour under it (onPick).
export default function AtlasCanvas({ image, model, cursor, onStrokeStart, onStroke, onStrokeEnd, onPick, label }) {
  const ref = useRef(null);
  const last = useRef(null);
  const [hover, setHover] = useState(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas.getContext('2d');
    const used = usedMask(model);
    const outer = new Uint8Array(TEXTURE * TEXTURE);
    for (const [key, part] of Object.entries(layout(model))) {
      if (!key.endsWith('/1')) continue;
      for (const [x, y, w, h] of Object.values(part.faces)) {
        for (let v = 0; v < h; v++) for (let u = 0; u < w; u++) outer[(y + v) * TEXTURE + x + u] = 1;
      }
    }
    for (let i = 0; i < TEXTURE * TEXTURE; i++) {
      const x = i % TEXTURE;
      const y = Math.floor(i / TEXTURE);
      const a = image[i * 4 + 3];
      if (!used[i]) {
        ctx.fillStyle = '#9d9d9d';
      } else if (a >= 128) {
        ctx.fillStyle = `rgb(${image[i * 4]},${image[i * 4 + 1]},${image[i * 4 + 2]})`;
      } else {
        const even = (x + y) % 2 === 0;
        ctx.fillStyle = outer[i] ? (even ? '#dfe6f7' : '#ccd6ee') : (even ? '#efefef' : '#dedede');
      }
      ctx.fillRect(x * SCALE, y * SCALE, SCALE, SCALE);
    }
    // Face outlines.
    ctx.strokeStyle = 'rgba(0, 0, 0, 0.4)';
    ctx.lineWidth = 1;
    for (const part of Object.values(layout(model))) {
      for (const [x, y, w, h] of Object.values(part.faces)) {
        ctx.strokeRect(x * SCALE + 0.5, y * SCALE + 0.5, w * SCALE - 1, h * SCALE - 1);
      }
    }
    if (hover !== null) {
      const marks = cursor ? cursor(hover) : [hover];
      for (const i of marks) {
        const x = (i % TEXTURE) * SCALE;
        const y = Math.floor(i / TEXTURE) * SCALE;
        ctx.strokeStyle = '#000';
        ctx.lineWidth = 2;
        ctx.strokeRect(x + 1, y + 1, SCALE - 2, SCALE - 2);
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = 1;
        ctx.strokeRect(x + 2.5, y + 2.5, SCALE - 5, SCALE - 5);
      }
    }
  }, [image, model, hover, cursor]);

  const texel = (e) => {
    const r = ref.current.getBoundingClientRect();
    const x = Math.floor(((e.clientX - r.left) / r.width) * TEXTURE);
    const y = Math.floor(((e.clientY - r.top) / r.height) * TEXTURE);
    if (x < 0 || y < 0 || x >= TEXTURE || y >= TEXTURE) return null;
    return [x, y];
  };

  const down = (e) => {
    const p = texel(e);
    if (!p) return;
    if (e.button === 2) {
      onPick?.(p[1] * TEXTURE + p[0]);
      return;
    }
    if (e.button !== 0) return;
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* synthetic or already released pointer */ }
    last.current = p;
    onStrokeStart(p[1] * TEXTURE + p[0]);
  };
  const move = (e) => {
    const p = texel(e);
    setHover(p ? p[1] * TEXTURE + p[0] : null);
    if (!last.current || !p) return;
    const [x0, y0] = last.current;
    if (x0 === p[0] && y0 === p[1]) return;
    onStroke(line(x0, y0, p[0], p[1]).slice(1));
    last.current = p;
  };
  const up = () => {
    if (!last.current) return;
    last.current = null;
    onStrokeEnd();
  };

  return (
    <canvas
      ref={ref}
      className="atlas"
      width={SIZE}
      height={SIZE}
      role="img"
      aria-label={label}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onPointerLeave={() => setHover(null)}
      onContextMenu={(e) => e.preventDefault()}
    />
  );
}
