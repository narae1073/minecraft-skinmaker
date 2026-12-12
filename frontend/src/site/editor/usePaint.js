// The painting state both editors share (the outfit editor on /create and the
// skin editor on /edit/{id}): the drawing being edited, its undo history, the
// tool, colour, brush and the stroke handlers the 3D view and the flat skin call.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { blank } from '../../community/compose';
import {
  History, apply, brush, dyeAll, dyeOp, eraseOp, fill, footprint, getPixel, hexToRgb, meanLuma, rgbToHex,
  setOp, shadeOp,
} from './pixels';

export const PALETTE = [
  '#1d1d21', '#474f52', '#9d9d97', '#f9fffe', '#b02e26', '#f9801d', '#fed83d', '#80c71f',
  '#5e7c16', '#3ab3da', '#169c9c', '#3c44aa', '#8932b8', '#c74ebd', '#f38baa', '#835432',
  '#f2c9a0', '#d8a07e', '#a8714e', '#6b4331',
];
// key: the keyboard shortcut. `hand` turns the 3D view and moves the flat skin.
export const TOOLS = [
  { id: 'hand', label: '손 (돌리기·옮기기)', short: '손', key: 'h' },
  { id: 'pen', label: '펜', short: '펜', key: 'b' },
  { id: 'eraser', label: '지우개', short: '지우개', key: 'e' },
  { id: 'fill', label: '채우기', short: '채우기', key: 'g' },
  { id: 'picker', label: '스포이트', short: '스포이트', key: 'i' },
  { id: 'darken', label: '어둡게', short: '어둡게', key: 'd' },
  { id: 'lighten', label: '밝게', short: '밝게', key: 'l' },
  { id: 'dye', label: '물들이기', short: '물들이기', key: 'r' },
];
// Tools that take the brush size; fill and the eyedropper work on one texel.
export const BRUSHED = new Set(['pen', 'eraser', 'darken', 'lighten', 'dye']);
// Tools that lay down the current colour (a swatch click switches to the pen otherwise).
const COLOURED = new Set(['pen', 'fill', 'dye']);
export const SIZES = [1, 2, 3];
const GRAIN = 0.07;

// readFull(): the composite the eyedropper reads (the drawing over everything under it).
// onSave: Ctrl+S.
export default function usePaint({ model, readFull, onSave }) {
  const drawing = useRef(blank());
  const history = useRef(new History());
  const stroke = useRef({ active: false, changed: false, op: null, touched: null });
  // No edit since the drawing was loaded (the outfit editor swaps the starting layer while this holds).
  const pristine = useRef(true);
  const [snap, setSnap] = useState(() => blank());
  const [hist, setHist] = useState({ undo: false, redo: false });
  const [tool, setTool] = useState('pen');
  const [color, setColor] = useState('#3c44aa');
  const [recent, setRecent] = useState([]);
  const [mirror, setMirror] = useState(false);
  const [size, setSize] = useState(1);
  const [grain, setGrain] = useState(false);
  // Bumped on every change, so a page can tell "edited since the last save".
  const [version, setVersion] = useState(0);

  const bump = useCallback(() => {
    setSnap(new Uint8ClampedArray(drawing.current));
    setHist({ undo: history.current.canUndo, redo: history.current.canRedo });
    setVersion((v) => v + 1);
  }, []);

  // Swap in a new drawing. keepHistory: the swap itself can be undone.
  const load = useCallback((image, { keepHistory = false, edited = false } = {}) => {
    if (keepHistory) history.current.push(drawing.current);
    else history.current = new History();
    drawing.current = image;
    pristine.current = !edited;
    bump();
  }, [bump]);

  const remember = useCallback((c) => setRecent((r) => [c, ...r.filter((x) => x !== c)].slice(0, 8)), []);

  // ---- strokes ------------------------------------------------------------------------
  const rgb = useMemo(() => hexToRgb(color), [color]);
  // The op a stroke applies, fixed when it starts (dyeing reads the drawing's
  // average brightness once, so a long stroke stays even).
  const opFor = useCallback((t) => {
    if (t === 'pen' || t === 'fill') return setOp(rgb, grain ? GRAIN : 0);
    if (t === 'eraser') return eraseOp;
    if (t === 'darken') return shadeOp(-1);
    if (t === 'lighten') return shadeOp(1);
    if (t === 'dye') {
      const ref = meanLuma(drawing.current);
      return ref === null ? null : dyeOp(rgb, ref);
    }
    return null;
  }, [rgb, grain]);

  const cursor = useCallback((i) => {
    if (tool === 'hand') return [];
    if (tool === 'picker') return [i];
    if (tool === 'fill') return footprint(model, i, 1, mirror);
    return footprint(model, i, size, mirror);
  }, [tool, model, size, mirror]);

  const pickAt = useCallback((i) => {
    const full = readFull();
    if (!full) return false;
    const px = getPixel(full, i);
    if (px[3] < 128) return false;
    setColor(rgbToHex(px));
    return true;
  }, [readFull]);

  const onStrokeStart = useCallback((i) => {
    if (tool === 'hand') return;
    if (tool === 'picker') {
      if (pickAt(i)) setTool('pen');
      return;
    }
    const op = opFor(tool);
    if (!op) return;
    history.current.push(drawing.current);
    stroke.current = { active: true, changed: false, op, touched: new Set() };
    const changed = tool === 'fill'
      ? fill(drawing.current, model, i, op, mirror)
      : apply(drawing.current, model, brush(model, i, size), op, mirror, stroke.current.touched);
    if (changed) {
      stroke.current.changed = true;
      pristine.current = false;
      bump();
    }
  }, [tool, model, mirror, size, opFor, pickAt, bump]);

  const onStroke = useCallback((indices) => {
    const { active, op, touched } = stroke.current;
    if (!active || !BRUSHED.has(tool)) return;
    let changed = false;
    for (const i of indices) changed = apply(drawing.current, model, brush(model, i, size), op, mirror, touched) || changed;
    if (changed) {
      stroke.current.changed = true;
      pristine.current = false;
      bump();
    }
  }, [tool, model, size, mirror, bump]);

  const onStrokeEnd = useCallback(() => {
    if (!stroke.current.active) return;   // the eyedropper does not start a stroke
    if (!stroke.current.changed) history.current.undoStack.pop();
    else if (COLOURED.has(tool)) remember(color);
    stroke.current = { active: false, changed: false, op: null, touched: null };
    bump();
  }, [tool, color, remember, bump]);

  const undo = useCallback(() => {
    const prev = history.current.undo(drawing.current);
    if (prev) { drawing.current = prev; bump(); }
  }, [bump]);
  const redo = useCallback(() => {
    const next = history.current.redo(drawing.current);
    if (next) { drawing.current = next; bump(); }
  }, [bump]);

  // Recolour every painted texel; false when there is nothing to dye.
  const dyeEverything = useCallback(() => {
    const before = new Uint8ClampedArray(drawing.current);
    if (!dyeAll(drawing.current, model, rgb)) return false;
    history.current.push(before);
    pristine.current = false;
    remember(color);
    bump();
    return true;
  }, [model, rgb, color, remember, bump]);

  const chooseColor = useCallback((c) => {
    setColor(c);
    setTool((t) => (COLOURED.has(t) ? t : 'pen'));
  }, []);

  // ---- keyboard ---------------------------------------------------------------------------
  const saveRef = useRef(onSave);
  useEffect(() => { saveRef.current = onSave; }, [onSave]);
  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest?.('input, textarea, select')) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
      if ((e.ctrlKey || e.metaKey) && k === 'y') { e.preventDefault(); redo(); return; }
      if ((e.ctrlKey || e.metaKey) && k === 's' && saveRef.current) { e.preventDefault(); saveRef.current(); return; }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const t = TOOLS.find((x) => x.key === k);
      if (t) setTool(t.id);
      if (k === 'm') setMirror((m) => !m);
      if (k === 'n') setGrain((g) => !g);
      if (k === '[') setSize((n) => Math.max(1, n - 1));
      if (k === ']') setSize((n) => Math.min(SIZES.length, n + 1));
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [undo, redo]);

  return {
    drawing, history, pristine, snap, hist, version, bump, load,
    tool, setTool, color, chooseColor, recent, remember, mirror, setMirror, size, setSize, grain, setGrain,
    cursor, pickAt, onStrokeStart, onStroke, onStrokeEnd, undo, redo, dyeEverything,
  };
}
