import { useEffect, useRef, useState } from 'react';
import { TEXTURE, layout, usedMask } from '../../community/compose';
import { i18n } from '../../i18n/index.js';
import { FACE_NAMES, PART_NAMES, describeTexel } from './names';
import { line } from './pixels';

const SCALE = 16;
const SIZE = TEXTURE * SCALE;
const ZOOMS = [1, 1.5, 2, 3, 4];

// The flat 64x64 skin, drawn 16x. Every texel a face reads is paintable; the
// gaps between faces are shaded and refuse paint. Outer-layer (L2) texels that
// are still empty show a blue-tinted checker, so the two layers stay apart.
// cursor(i) -> the texels a click at i would change (outlined under the mouse);
// the right button picks the colour under it (onPick). paintable=false (the hand
// tool) leaves the left button to the pane, which moves the view.
function AtlasCanvas({ image, model, cursor, paintable = true, labels = false, onStrokeStart, onStroke, onStrokeEnd, onPick, onHover, label }) {
  const ref = useRef(null);
  const last = useRef(null);
  const [hover, setHover] = useState(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas.getContext('2d');
    const used = usedMask(model);
    const outer = new Uint8Array(TEXTURE * TEXTURE);
    const parts = layout(model);
    for (const [key, part] of Object.entries(parts)) {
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
    // Face outlines, and their names when asked.
    ctx.strokeStyle = 'rgba(0, 0, 0, 0.45)';
    ctx.lineWidth = 2;
    for (const part of Object.values(parts)) {
      for (const [x, y, w, h] of Object.values(part.faces)) {
        ctx.strokeRect(x * SCALE + 1, y * SCALE + 1, w * SCALE - 2, h * SCALE - 2);
      }
    }
    if (labels) {
      ctx.font = "14px NeoDunggeunmo, 'Galmuri11', monospace";
      ctx.textBaseline = 'top';
      for (const [key, part] of Object.entries(parts)) {
        const [name, layer] = key.split('/');
        for (const [face, [x, y, w]] of Object.entries(part.faces)) {
          let text = i18n.t(FACE_NAMES[face]);
          const full = `${i18n.t(PART_NAMES[name])} ${text}`;
          if (face === 'front' && ctx.measureText(full).width < w * SCALE - 6) text = full;
          if (ctx.measureText(text).width > w * SCALE - 4) text = text.slice(0, 1);
          ctx.fillStyle = 'rgba(255, 255, 255, 0.85)';
          ctx.fillText(text, x * SCALE + 4, y * SCALE + 4);
          ctx.fillStyle = layer === '1' ? '#1f3d9e' : '#1a1a1a';
          ctx.fillText(text, x * SCALE + 3, y * SCALE + 3);
        }
      }
    }
    if (hover !== null) {
      for (const i of cursor ? cursor(hover) : [hover]) {
        const x = (i % TEXTURE) * SCALE;
        const y = Math.floor(i / TEXTURE) * SCALE;
        ctx.strokeStyle = '#000';
        ctx.lineWidth = 3;
        ctx.strokeRect(x + 1.5, y + 1.5, SCALE - 3, SCALE - 3);
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = 2;
        ctx.strokeRect(x + 4, y + 4, SCALE - 8, SCALE - 8);
      }
    }
  }, [image, model, hover, cursor, labels]);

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
    if (e.button !== 0 || !paintable) return;
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* synthetic or already released pointer */ }
    last.current = p;
    onStrokeStart(p[1] * TEXTURE + p[0]);
  };
  const move = (e) => {
    const p = texel(e);
    const i = p ? p[1] * TEXTURE + p[0] : null;
    setHover(paintable ? i : null);
    onHover?.(i);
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
      className={`atlas${paintable ? '' : ' is-hand'}`}
      width={SIZE}
      height={SIZE}
      role="img"
      aria-label={label}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onPointerLeave={() => { setHover(null); onHover?.(null); }}
      onContextMenu={(e) => e.preventDefault()}
    />
  );
}

// The flat skin with its own zoom: the wheel zooms around the mouse, the hand
// tool or the middle button drags it around, and the line under it names the
// face under the mouse.
export default function AtlasPane({ image, model, paint, label, hint }) {
  const box = useRef(null);
  const pan = useRef(null);
  const [zoom, setZoom] = useState(1);
  const [labels, setLabels] = useState(false);
  const [info, setInfo] = useState(null);
  const hand = paint.tool === 'hand';

  const zoomTo = (next, cx = 0.5, cy = 0.5) => {
    const el = box.current;
    if (!el) return;
    const z = Math.min(ZOOMS.at(-1), Math.max(1, next));
    // Keep the point under the mouse (cx, cy are fractions of the box) where it is.
    const px = (el.scrollLeft + cx * el.clientWidth) / (el.scrollWidth || 1);
    const py = (el.scrollTop + cy * el.clientHeight) / (el.scrollHeight || 1);
    setZoom(z);
    requestAnimationFrame(() => {
      el.scrollLeft = px * el.scrollWidth - cx * el.clientWidth;
      el.scrollTop = py * el.scrollHeight - cy * el.clientHeight;
    });
  };
  const step = (dir) => {
    const at = ZOOMS.findIndex((z) => z >= zoom);
    return ZOOMS[Math.min(ZOOMS.length - 1, Math.max(0, (at < 0 ? 0 : at) + dir))];
  };

  // Wheel = zoom (a non-passive listener, so the page does not scroll as well).
  const zoomRef = useRef(zoomTo);
  useEffect(() => { zoomRef.current = (dir, cx, cy) => zoomTo(step(dir), cx, cy); });
  useEffect(() => {
    const el = box.current;
    const onWheel = (e) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomRef.current(e.deltaY < 0 ? 1 : -1, (e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  const panStart = (e) => {
    if (!(hand && e.button === 0) && e.button !== 1) return;
    e.preventDefault();
    pan.current = { x: e.clientX, y: e.clientY, left: box.current.scrollLeft, top: box.current.scrollTop };
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* synthetic pointer */ }
  };
  const panMove = (e) => {
    if (!pan.current) return;
    box.current.scrollLeft = pan.current.left - (e.clientX - pan.current.x);
    box.current.scrollTop = pan.current.top - (e.clientY - pan.current.y);
  };
  const panEnd = () => { pan.current = null; };

  return (
    <>
      <div className="atlas-bar">
        <div className="seg" role="group" aria-label="확대">
          <button type="button" onClick={() => zoomTo(step(-1))} disabled={zoom <= 1} aria-label="축소">−</button>
          <span className="zoom-level" aria-live="polite">{`${Math.round(zoom * 100)}%`}</span>
          <button type="button" onClick={() => zoomTo(step(1))} disabled={zoom >= ZOOMS.at(-1)} aria-label="확대">+</button>
          <button type="button" onClick={() => zoomTo(1)} disabled={zoom === 1}>맞춤</button>
        </div>
        <button type="button" className="seg-toggle" aria-pressed={labels} onClick={() => setLabels((v) => !v)}>칸 이름</button>
      </div>
      <div className={`atlas-box${hand ? ' is-hand' : ''}`} ref={box}
        onPointerDown={panStart} onPointerMove={panMove} onPointerUp={panEnd} onPointerCancel={panEnd}>
        <div className="atlas-zoom" style={{ width: `${zoom * 100}%` }}>
          <AtlasCanvas image={image} model={model} cursor={paint.cursor} paintable={!hand} labels={labels}
            onPick={paint.pickAt} onHover={(i) => setInfo(i === null ? null : describeTexel(model, i))}
            onStrokeStart={paint.onStrokeStart} onStroke={paint.onStroke} onStrokeEnd={paint.onStrokeEnd} label={label} />
        </div>
      </div>
      <p className="pane-hint atlas-info" data-i18n-skip={info ? '' : undefined}>{info || hint}</p>
    </>
  );
}
