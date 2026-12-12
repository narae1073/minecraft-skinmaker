import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { blank, clearUnused, convert } from '../../community/compose';
import { api, get, loginHref } from '../api';
import { useAuth } from '../auth';
import { CATEGORIES, CATEGORY_LIST } from '../categories';
import { useNotice } from '../components/notice';
import AtlasCanvas from '../editor/AtlasCanvas';
import { fromDataURL, loadBases, loadImage, loadLook, toDataURL } from '../editor/images';
import PaintViewer from '../editor/PaintViewer';
import {
  History, apply, brush, dyeAll, dyeOp, eraseOp, fill, footprint, getPixel, hexToRgb, isEmpty, meanLuma, rgbToHex,
  setOp, shadeOp,
} from '../editor/pixels';
import { compose, startingLayer } from '../editor/scene';
import { NotFoundBody } from './NotFound';

const PALETTE = [
  '#1d1d21', '#474f52', '#9d9d97', '#f9fffe', '#b02e26', '#f9801d', '#fed83d', '#80c71f',
  '#5e7c16', '#3ab3da', '#169c9c', '#3c44aa', '#8932b8', '#c74ebd', '#f38baa', '#835432',
  '#f2c9a0', '#d8a07e', '#a8714e', '#6b4331',
];
const TOOLS = [
  { id: 'pen', label: '펜', key: 'b' },
  { id: 'eraser', label: '지우개', key: 'e' },
  { id: 'fill', label: '채우기', key: 'g' },
  { id: 'picker', label: '스포이트', key: 'i' },
  { id: 'darken', label: '어둡게', key: 'd' },
  { id: 'lighten', label: '밝게', key: 'l' },
  { id: 'dye', label: '물들이기', key: 'r' },
];
// Tools that take the brush size; fill and the eyedropper work on one texel.
const BRUSHED = new Set(['pen', 'eraser', 'darken', 'lighten', 'dye']);
// Tools that lay down the current colour (a swatch click switches to the pen otherwise).
const COLOURED = new Set(['pen', 'fill', 'dye']);
const SIZES = [1, 2, 3];
const GRAIN = 0.07;
const OTHERS = [
  { id: 'show', label: '보이기' },
  { id: 'dim', label: '흐리게' },
  { id: 'hide', label: '숨기기' },
];
const draftKey = (id) => `skinmaker.editor.${id || 'new'}`;

function readDraft(id) {
  try {
    return JSON.parse(localStorage.getItem(draftKey(id)) || 'null');
  } catch {
    return null;
  }
}

export default function EditorPage() {
  const { id } = useParams();
  const editing = Boolean(id);
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const notice = useNotice();
  const { user, login, loading: authLoading } = useAuth();

  const [bases, setBases] = useState(null);
  const [failure, setFailure] = useState(null);
  const [meta, setMeta] = useState({ name: '', category: 'top', baseId: 'a', lookId: '' });
  const [look, setLook] = useState(null);
  const [myLooks, setMyLooks] = useState([]);
  // A copy of the drawing for rendering; the ref is the working copy strokes mutate.
  const [snap, setSnap] = useState(() => blank());
  const [hist, setHist] = useState({ undo: false, redo: false });
  const [tool, setTool] = useState('pen');
  const [color, setColor] = useState('#3c44aa');
  const [recent, setRecent] = useState([]);
  const [mirror, setMirror] = useState(false);
  const [size, setSize] = useState(1);
  const [grain, setGrain] = useState(false);
  const [layer, setLayer] = useState('L1');
  const [others, setOthers] = useState('show');
  const [view, setView] = useState(null);
  const [pane, setPane] = useState('3d');
  const [saving, setSaving] = useState(false);
  const [ready, setReady] = useState(false);

  const drawing = useRef(blank());
  const history = useRef(new History());
  const stroke = useRef({ active: false, changed: false, op: null, touched: null });
  const pristine = useRef(true);

  const base = useMemo(() => bases?.find((b) => b.id === meta.baseId) || null, [bases, meta.baseId]);
  const model = base?.model || 'classic';
  const bump = () => {
    setSnap(new Uint8ClampedArray(drawing.current));
    setHist({ undo: history.current.canUndo, redo: history.current.canRedo });
  };

  // ---- loading -------------------------------------------------------------------
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const all = await loadBases();
        if (!live) return;
        setBases(all);
        const draft = readDraft(id);
        let next = { name: '', category: CATEGORIES[params.get('category')] ? params.get('category') : 'top', baseId: 'a', lookId: '' };
        let image = null;
        if (editing) {
          const { item } = await get(`/api/v1/items/${id}`);
          if (!item.mine) throw Object.assign(new Error('내가 올린 의상만 고칠 수 있어요.'), { status: 403 });
          next = { name: item.name, category: item.category, baseId: item.model === 'slim' ? 'b' : 'a', lookId: '' };
          image = await loadImage(item.png_url);
        }
        if (draft?.drawing) {
          next = { ...next, ...draft.meta, lookId: '' };
          image = await fromDataURL(draft.drawing);
          pristine.current = false;
          notice('저장하지 않은 그림을 이어서 열었어요.');
        }
        if (!live) return;
        const b = all.find((x) => x.id === next.baseId) || all[0];
        drawing.current = image || startingLayer(b, next.category);
        setMeta({ ...next, baseId: b.id });
        setReady(true);
        bump();
      } catch (e) {
        if (live) setFailure(e);
      }
    })();
    return () => { live = false; };
    // Load once per item; later changes are the user's own.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    if (!user) return undefined;
    let live = true;
    get('/api/v1/outfits?owner=me&sort=new&limit=60')
      .then((data) => live && setMyLooks(data.outfits))
      .catch(() => {});
    return () => { live = false; };
  }, [user]);

  // Autosave the work in progress (also carries it through the sign-in redirect).
  useEffect(() => {
    if (!ready) return undefined;
    const t = setTimeout(() => {
      // Opening the page and leaving is not a draft.
      if (pristine.current && !meta.name.trim()) return;
      try {
        localStorage.setItem(draftKey(id), JSON.stringify({
          meta: { name: meta.name, category: meta.category, baseId: meta.baseId },
          drawing: toDataURL(snap),
        }));
      } catch { /* storage full or private mode: the editor still works */ }
    }, 600);
    return () => clearTimeout(t);
  }, [snap, meta, ready, id]);

  // ---- the picture -------------------------------------------------------------------
  const scene = useMemo(() => {
    if (!base) return null;
    return compose({ base, look, category: meta.category, drawing: snap, others });
  }, [base, look, meta.category, others, snap]);

  const switchBase = useCallback((baseId, nextLook = null) => {
    const target = bases.find((b) => b.id === baseId);
    if (target.model !== model) {
      drawing.current = convert(drawing.current, model, target.model);
      history.current = new History();
    }
    setLook(nextLook);
    setMeta((m) => ({ ...m, baseId, lookId: nextLook ? nextLook.id : '' }));
    bump();
  }, [bases, model]);

  const chooseBackground = async (value) => {
    if (value === 'a' || value === 'b') {
      switchBase(value);
      return;
    }
    try {
      const loaded = await loadLook(value);
      switchBase(loaded.base, loaded);
    } catch (e) {
      notice(e.message, 'error');
    }
  };

  const chooseCategory = (category) => {
    if (pristine.current && base) {
      drawing.current = startingLayer(base, category);
      bump();
    }
    setMeta((m) => ({ ...m, category }));
  };

  const restart = (fromDefault) => {
    if (!base) return;
    history.current.push(drawing.current);
    drawing.current = fromDefault ? startingLayer(base, meta.category) : blank();
    pristine.current = fromDefault;
    bump();
  };

  // ---- strokes -------------------------------------------------------------------------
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
    if (tool === 'picker') return [i];
    if (tool === 'fill') return footprint(model, i, 1, mirror);
    return footprint(model, i, size, mirror);
  }, [tool, model, size, mirror]);

  const pickAt = useCallback((i) => {
    const px = getPixel(scene.full, i);
    if (px[3] < 128) return false;
    setColor(rgbToHex(px));
    return true;
  }, [scene]);

  const onStrokeStart = useCallback((i) => {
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
  }, [tool, model, mirror, size, opFor, pickAt]);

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
  }, [tool, model, size, mirror]);

  const onStrokeEnd = useCallback(() => {
    if (!stroke.current.active) return;   // the eyedropper does not start a stroke
    if (!stroke.current.changed) history.current.undoStack.pop();
    else if (COLOURED.has(tool)) setRecent((r) => [color, ...r.filter((c) => c !== color)].slice(0, 8));
    stroke.current = { active: false, changed: false, op: null, touched: null };
    bump();
  }, [tool, color]);

  const dyeEverything = () => {
    const before = new Uint8ClampedArray(drawing.current);
    if (!dyeAll(drawing.current, model, rgb)) {
      notice('물들일 그림이 없어요. 먼저 칠해 주세요.', 'error');
      return;
    }
    history.current.push(before);
    pristine.current = false;
    setRecent((r) => [color, ...r.filter((c) => c !== color)].slice(0, 8));
    bump();
  };

  const chooseColor = (c) => {
    setColor(c);
    if (!COLOURED.has(tool)) setTool('pen');
  };

  const undo = useCallback(() => {
    const prev = history.current.undo(drawing.current);
    if (prev) { drawing.current = prev; bump(); }
  }, []);
  const redo = useCallback(() => {
    const next = history.current.redo(drawing.current);
    if (next) { drawing.current = next; bump(); }
  }, []);

  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest?.('input, textarea, select')) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return; }
      if ((e.ctrlKey || e.metaKey) && k === 'y') { e.preventDefault(); redo(); return; }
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

  // ---- save ------------------------------------------------------------------------------
  const save = async () => {
    if (!meta.name.trim()) {
      notice('의상 이름을 입력해 주세요.', 'error');
      document.getElementById('editor-name')?.focus();
      return;
    }
    const image = clearUnused(drawing.current, model);
    if (isEmpty(image)) {
      notice('빈 그림은 올릴 수 없어요. 한 칸 이상 그려 주세요.', 'error');
      return;
    }
    if (!user) {
      if (login.google) window.location.href = loginHref(location.pathname + location.search);
      else notice('저장하려면 로그인해야 해요. 그림은 이 브라우저에 남아 있어요.', 'error');
      return;
    }
    setSaving(true);
    try {
      const body = { name: meta.name, category: meta.category, model, png: toDataURL(image) };
      const data = editing ? await api('PUT', `/api/v1/items/${id}`, body) : await api('POST', '/api/v1/items', body);
      localStorage.removeItem(draftKey(id));
      notice(editing ? '의상을 고쳤어요.' : '의상을 올렸어요.');
      navigate(`/items/${data.item.id}`);
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const discardDraft = () => {
    if (!window.confirm('저장하지 않은 그림을 버리고 처음부터 시작할까요?')) return;
    localStorage.removeItem(draftKey(id));
    window.location.reload();
  };

  // ---- render ------------------------------------------------------------------------------
  if (failure?.status === 404) return <NotFoundBody title="의상을 찾을 수 없어요" />;
  if (failure) {
    return (
      <div className="empty page-empty">
        <h1>에디터를 열 수 없어요</h1>
        <p>{failure.message}</p>
        <Link className="btn btn-primary" to="/">갤러리로 가기</Link>
      </div>
    );
  }
  if (!scene || authLoading) return <p className="page-loading">에디터를 준비하는 중...</p>;

  const cat = CATEGORIES[meta.category];
  const toolButtons = TOOLS.map((t) => (
    <button key={t.id} type="button" className="tool" aria-pressed={tool === t.id} onClick={() => setTool(t.id)}
      title={`${t.label} (${t.key.toUpperCase()})`}>
      {t.label}
    </button>
  ));
  const undoButtons = (
    <>
      <button type="button" className="tool" onClick={undo} disabled={!hist.undo} title="실행 취소 (Ctrl+Z)">되돌리기</button>
      <button type="button" className="tool" onClick={redo} disabled={!hist.redo} title="다시 실행 (Ctrl+Shift+Z)">다시</button>
    </>
  );
  const swatchList = [...recent, ...PALETTE.filter((c) => !recent.includes(c))];
  const swatch = (c) => (
    <button key={c} type="button" className="swatch-btn" style={{ background: c }} aria-label={`색 ${c}`}
      aria-pressed={c === color} onClick={() => chooseColor(c)} />
  );
  const bgValue = meta.lookId || meta.baseId;
  const label = `${meta.name || '새 의상'} 편집 화면`;

  return (
    <div className="editor" style={{ '--dye': cat.dye }}>
      <h1 className="sr-only">{editing ? '의상 수정' : '의상 만들기'}</h1>
      <div className="editor-bar">
        <label className="field field-name">
          <span>이름</span>
          <input id="editor-name" value={meta.name} maxLength={40} placeholder="예: 파란 후드티"
            onChange={(e) => setMeta((m) => ({ ...m, name: e.target.value }))} />
        </label>
        <label className="field">
          <span>카테고리</span>
          <select value={meta.category} onChange={(e) => chooseCategory(e.target.value)}>
            {CATEGORY_LIST.map((c) => <option key={c} value={c}>{CATEGORIES[c].label}</option>)}
          </select>
        </label>
        <label className="field">
          <span>배경 캐릭터</span>
          <select value={bgValue} onChange={(e) => chooseBackground(e.target.value)}>
            {bases.map((b) => <option key={b.id} value={b.id}>{`${b.name} (${b.model === 'slim' ? '얇은 팔' : '보통 팔'})`}</option>)}
            {myLooks.length > 0 && (
              <optgroup label="내 코디">
                {myLooks.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
              </optgroup>
            )}
          </select>
        </label>
        <div className="editor-bar-actions">
          {readDraft(id) && <button type="button" className="btn-text" onClick={discardDraft}>처음부터</button>}
          <button type="button" className="btn btn-primary" onClick={save} disabled={saving}>
            {saving ? '저장 중...' : editing ? '고친 내용 저장' : '저장하고 올리기'}
          </button>
        </div>
      </div>

      <div className="editor-body">
        <aside className="toolbox" aria-label="도구">
          <div className="tool-group main-tools" role="group" aria-label="그리기 도구">{toolButtons}</div>
          <div className="tool-group undo-tools" role="group" aria-label="실행 취소">{undoButtons}</div>
          <div className="tool-group sizes" role="group" aria-label="붓 크기">
            <span className="group-label">붓 크기</span>
            {SIZES.map((n) => (
              <button key={n} type="button" className="tool tool-size" aria-pressed={size === n} onClick={() => setSize(n)}
                title={`붓 ${n}×${n} ([ ])`} disabled={!BRUSHED.has(tool)}>
                <span className="size-dot" style={{ '--n': n }} aria-hidden="true" />
                <span className="sr-only">{`${n}×${n}`}</span>
              </button>
            ))}
          </div>
          <label className="toggle">
            <input type="checkbox" checked={mirror} onChange={(e) => setMirror(e.target.checked)} />
            좌우 대칭 (M)
          </label>
          <label className="toggle">
            <input type="checkbox" checked={grain} onChange={(e) => setGrain(e.target.checked)} />
            질감 넣기 (N)
          </label>
          <fieldset className="choice">
            <legend>3D에서 칠할 층</legend>
            <label><input type="radio" name="layer" checked={layer === 'L1'} onChange={() => setLayer('L1')} /> 안쪽</label>
            <label><input type="radio" name="layer" checked={layer === 'L2'} onChange={() => setLayer('L2')} /> 바깥 (겉옷·머리 볼륨)</label>
          </fieldset>
          <fieldset className="choice">
            <legend>다른 옷</legend>
            {OTHERS.map((o) => (
              <label key={o.id}><input type="radio" name="others" checked={others === o.id} onChange={() => setOthers(o.id)} /> {o.label}</label>
            ))}
          </fieldset>
          <div className="palette" role="group" aria-label="색">
            <label className="current-color">
              <input type="color" value={color} onChange={(e) => chooseColor(e.target.value)} />
              <span>{color}</span>
            </label>
            <div className="swatches">{swatchList.map(swatch)}</div>
            <button type="button" className="tool dye-all" onClick={dyeEverything}
              title="그림의 명암은 그대로 두고 색만 바꿔요">이 색으로 전체 물들이기</button>
          </div>
          <div className="tool-group start" role="group" aria-label="다시 시작">
            <button type="button" className="btn-text" onClick={() => restart(true)}>기본 옷에서 다시 시작</button>
            <button type="button" className="btn-text" onClick={() => restart(false)}>모두 지우기</button>
          </div>
        </aside>

        <div className="canvases">
          <div className="pane-switch" role="group" aria-label="보기">
            <button type="button" aria-pressed={pane === '3d'} onClick={() => setPane('3d')}>3D</button>
            <button type="button" aria-pressed={pane === '2d'} onClick={() => setPane('2d')}>펼친 그림</button>
          </div>
          <section className={`pane pane-3d${pane === '3d' ? ' is-open' : ''}`} aria-label="3D">
            <PaintViewer image={scene.shown} model={model} layer={layer} view={view} cursor={cursor}
              onStrokeStart={onStrokeStart} onStroke={onStroke} onStrokeEnd={onStrokeEnd} label={label} />
            <div className="view-buttons" role="group" aria-label="방향">
              {[['front', '앞'], ['back', '뒤'], ['left', '왼쪽'], ['right', '오른쪽']].map(([v, l]) => (
                <button key={v} type="button" onClick={() => setView({ name: v, at: Date.now() })}>{l}</button>
              ))}
            </div>
            <p className="pane-hint">왼쪽 버튼(한 손가락)으로 칠하고, 오른쪽 버튼(두 손가락)으로 돌려요.</p>
          </section>
          <section className={`pane pane-2d${pane === '2d' ? ' is-open' : ''}`} aria-label="펼친 그림">
            <AtlasCanvas image={scene.shown} model={model} cursor={cursor} onPick={pickAt}
              onStrokeStart={onStrokeStart} onStroke={onStroke} onStrokeEnd={onStrokeEnd} label={label} />
            <p className="pane-hint">회색 칸은 스킨이 쓰지 않는 자리예요. 파란 바둑판은 바깥 층(겉옷·머리 볼륨)이에요. 오른쪽 버튼으로 색을 집어요.</p>
          </section>
        </div>
      </div>

      {/* Phones: the tools, undo and colours stay at the bottom of the screen while you paint. */}
      <div className="quickbar" role="toolbar" aria-label="빠른 도구">
        <div className="quickbar-row">{toolButtons}</div>
        <div className="quickbar-colors">
          <input type="color" className="quick-color" value={color} aria-label="색 고르기" onChange={(e) => chooseColor(e.target.value)} />
          <div className="quickbar-row">{swatchList.slice(0, 12).map(swatch)}</div>
          {undoButtons}
        </div>
      </div>
    </div>
  );
}
