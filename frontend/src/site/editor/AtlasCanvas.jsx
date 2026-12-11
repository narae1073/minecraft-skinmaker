import { useEffect, useRef, useState } from 'react';
import { TEXTURE, layout, usedMask } from '../../community/compose';
import { line, mirrorIndex } from './pixels';

const SCALE = 8;
const SIZE = TEXTURE * SCALE;

// The flat 64x64 skin, drawn 8x. Every texel a face reads is paintable; the
// gaps between faces are shaded and refuse paint. Outer-layer (L2) texels that
// are still empty show a blue-tinted checker, so the two layers stay apart.
export default function AtlasCanvas({ image, model, mirror, onStrokeStart, onStroke, onStrokeEnd, label }) {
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
        ctx.fillStyle = '#c3c8d2';
      } else if (a >= 128) {
        ctx.fillStyle = `rgb(${image[i * 4]},${image[i * 4 + 1]},${image[i * 4 + 2]})`;
      } else {
        const even = (x + y) % 2 === 0;
        ctx.fillStyle = outer[i] ? (even ? '#eef3ff' : '#dfe7fa') : (even ? '#ffffff' : '#eceef3');
      }
      ctx.fillRect(x * SCALE, y * SCALE, SCALE, SCALE);
    }
    // Face outlines.
    ctx.strokeStyle = 'rgba(28, 34, 51, 0.35)';
    ctx.lineWidth = 1;
    for (const part of Object.values(layout(model))) {
      for (const [x, y, w, h] of Object.values(part.faces)) {
        ctx.strokeRect(x * SCALE + 0.5, y * SCALE + 0.5, w * SCALE - 1, h * SCALE - 1);
      }
    }
    if (hover !== null) {
      const marks = [hover];
      if (mirror) {
        const m = mirrorIndex(model, hover);
        if (m !== null && m !== hover) marks.push(m);
      }
      marks.forEach((i, n) => {
        ctx.strokeStyle = n === 0 ? '#1c2233' : '#2546a8';
        ctx.lineWidth = 2;
        ctx.strokeRect((i % TEXTURE) * SCALE + 1, Math.floor(i / TEXTURE) * SCALE + 1, SCALE - 2, SCALE - 2);
      });
    }
  }, [image, model, hover, mirror]);

  const texel = (e) => {
    const r = ref.current.getBoundingClientRect();
    const x = Math.floor(((e.clientX - r.left) / r.width) * TEXTURE);
    const y = Math.floor(((e.clientY - r.top) / r.height) * TEXTURE);
    if (x < 0 || y < 0 || x >= TEXTURE || y >= TEXTURE) return null;
    return [x, y];
  };

  const down = (e) => {
    if (e.button !== 0) return;
    const p = texel(e);
    if (!p) return;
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
    />
  );
}
