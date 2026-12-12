import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { clearUnused, convert } from '../../community/compose';
import { api, get, loginHref } from '../api';
import { useAuth } from '../auth';
import { CATEGORIES, CATEGORY_LIST } from '../categories';
import { useNotice } from '../components/notice';
import { ColorPanel, ViewPanel } from '../editor/EditorUI';
import { fromDataURL, loadBases, loadImage, loadLook, toDataURL } from '../editor/images';
import { isEmpty } from '../editor/pixels';
import { compose, startingLayer } from '../editor/scene';
import usePaint from '../editor/usePaint';
import Workspace from '../editor/Workspace';
import { NotFoundBody } from './NotFound';
import useTitle from '../components/useTitle';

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
  useTitle(editing ? '의상 수정' : '의상 만들기');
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
  const [layer, setLayer] = useState('L1');
  const [others, setOthers] = useState('show');
  const [hidden, setHidden] = useState(() => new Set());
  const [saving, setSaving] = useState(false);
  const [ready, setReady] = useState(false);

  const base = useMemo(() => bases?.find((b) => b.id === meta.baseId) || null, [bases, meta.baseId]);
  const model = base?.model || 'classic';
  const sceneRef = useRef(null);
  const readFull = useCallback(() => sceneRef.current?.full, []);
  const saveRef = useRef(null);
  const paint = usePaint({ model, readFull, onSave: () => saveRef.current?.() });
  const { drawing, pristine, snap, load } = paint;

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
        let edited = false;
        if (editing) {
          const { item } = await get(`/api/v1/items/${id}`);
          if (!item.mine) throw Object.assign(new Error('내가 올린 의상만 고칠 수 있어요.'), { status: 403 });
          next = { name: item.name, category: item.category, baseId: item.model === 'slim' ? 'b' : 'a', lookId: '' };
          image = await loadImage(item.png_url);
        }
        if (draft?.drawing) {
          next = { ...next, ...draft.meta, lookId: '' };
          image = await fromDataURL(draft.drawing);
          edited = true;
          notice('저장하지 않은 그림을 이어서 열었어요.');
        }
        if (!live) return;
        const b = all.find((x) => x.id === next.baseId) || all[0];
        load(image || startingLayer(b, next.category), { edited });
        setMeta({ ...next, baseId: b.id });
        setReady(true);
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
  }, [snap, meta, ready, id, pristine]);

  // ---- the picture -------------------------------------------------------------------
  const scene = useMemo(() => {
    if (!base) return null;
    return compose({ base, look, category: meta.category, drawing: snap, others });
  }, [base, look, meta.category, others, snap]);
  useEffect(() => { sceneRef.current = scene; }, [scene]);

  const switchBase = (baseId, nextLook = null) => {
    const target = bases.find((b) => b.id === baseId);
    if (target.model !== model) load(convert(drawing.current, model, target.model), { edited: !pristine.current });
    setLook(nextLook);
    setMeta((m) => ({ ...m, baseId, lookId: nextLook ? nextLook.id : '' }));
  };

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
    if (pristine.current && base) load(startingLayer(base, category));
    setMeta((m) => ({ ...m, category }));
  };

  const restart = (fromDefault) => {
    if (!base) return;
    load(fromDefault ? startingLayer(base, meta.category) : new Uint8ClampedArray(drawing.current.length),
      { keepHistory: true, edited: !fromDefault });
  };

  const dyeAll = () => {
    if (!paint.dyeEverything()) notice('물들일 그림이 없어요. 먼저 칠해 주세요.', 'error');
  };

  // ---- save ------------------------------------------------------------------------------
  const save = async () => {
    if (saving) return;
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
  useEffect(() => { saveRef.current = save; });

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

      <Workspace paint={paint} image={scene.shown} model={model} layer={layer} hidden={hidden} label={label}>
        <ColorPanel paint={paint} onDyeAll={dyeAll} />
        <ViewPanel layer={layer} setLayer={setLayer} others={others} setOthers={setOthers} othersLegend="다른 옷"
          hidden={hidden} setHidden={setHidden} />
        <div className="side-section start" role="group" aria-label="다시 시작">
          <button type="button" className="btn-text" onClick={() => restart(true)}>기본 옷에서 다시 시작</button>
          <button type="button" className="btn-text" onClick={() => restart(false)}>모두 지우기</button>
        </div>
      </Workspace>
    </div>
  );
}
