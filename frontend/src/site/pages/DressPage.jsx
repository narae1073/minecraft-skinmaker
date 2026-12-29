import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { dress } from '../../community/compose';
import { api, download, get, loginHref, saveBlob } from '../api';
import { useAuth } from '../auth';
import { CATEGORIES } from '../categories';
import { Figure } from '../components/Card';
import { useNotice } from '../components/notice';
import { loadBases, loadImage, toDataURL } from '../editor/images';
import PaintViewer from '../editor/PaintViewer';
import { SLOT_ORDER, emptyWardrobe, fromLook, sameSlots, takeOff, toSlots, wear, worn } from '../dress/wardrobe';
import useTitle from '../components/useTitle';

const STORE = 'skinmaker.dress';
const SOURCES = [
  { id: 'popular', label: '인기', query: 'sort=popular' },
  { id: 'new', label: '최신', query: 'sort=new' },
  { id: 'mine', label: '내 의상', query: 'owner=me&sort=new', login: true },
  { id: 'hearted', label: '하트한 의상', query: 'hearted=1&sort=new', login: true },
];

function readStore() {
  try {
    const w = JSON.parse(localStorage.getItem(STORE) || 'null');
    return w && w.slots ? w : null;
  } catch {
    return null;
  }
}

// Items of one category to choose from.
function Chooser({ category, wornIds, onPick, onClose }) {
  const { user } = useAuth();
  const [source, setSource] = useState('popular');
  const [state, setState] = useState({ list: [], next: null, loading: true, error: '' });
  const src = SOURCES.find((s) => s.id === source);

  const load = useCallback(async (cursor) => {
    setState((s) => ({ ...s, loading: true, error: '' }));
    try {
      const data = await get(`/api/v1/items?category=${category}&${src.query}&limit=18${cursor ? `&cursor=${cursor}` : ''}`);
      setState((s) => ({ list: cursor ? [...s.list, ...data.items] : data.items, next: data.next, loading: false, error: '' }));
    } catch (e) {
      setState((s) => ({ ...s, loading: false, error: e.message }));
    }
  }, [category, src]);
  useEffect(() => { load(null); }, [load]);

  const cat = CATEGORIES[category];
  return (
    <section className="chooser" aria-labelledby="chooser-title" style={{ '--dye': cat.dye }}>
      <div className="chooser-head">
        <h2 id="chooser-title">{`${cat.label} 고르기`}</h2>
        <button type="button" className="btn-text" onClick={onClose}>닫기</button>
      </div>
      <div className="sorts" role="group" aria-label="어디서 고를까요">
        {SOURCES.filter((s) => !s.login || user).map((s) => (
          <button key={s.id} type="button" aria-pressed={source === s.id} onClick={() => setSource(s.id)}>{s.label}</button>
        ))}
      </div>
      {state.error && <p className="page-error" role="alert">{state.error}</p>}
      {!state.loading && !state.error && state.list.length === 0 && (
        <div className="empty">
          <p>{source === 'popular' || source === 'new' ? `아직 ${cat.label} 의상이 없어요.` : '여기에는 아직 의상이 없어요.'}</p>
          <Link className="btn" to={`/create?category=${category}`}>{`${cat.label} 그리기`}</Link>
        </div>
      )}
      <ul className="choices" aria-busy={state.loading}>
        {state.list.map((it) => (
          <li key={it.id}>
            <button type="button" className="choice-btn" aria-pressed={wornIds.has(it.id)} onClick={() => onPick(it)}>
              <Figure src={it.thumb_url} dye={cat.dye} alt="" cut={category} />
              <span className="choice-name" data-i18n-skip="">{it.name}</span>
              <span className="choice-owner" data-i18n-skip="">{it.owner.name}</span>
            </button>
          </li>
        ))}
      </ul>
      {state.next !== null && (
        <div className="more">
          <button type="button" className="btn" disabled={state.loading} onClick={() => load(state.next)}>더 보기</button>
        </div>
      )}
    </section>
  );
}

export default function DressPage() {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const notice = useNotice();
  const { user, login } = useAuth();
  useTitle('입혀보기');

  const [bases, setBases] = useState(null);
  const [w, setW] = useState(null);
  const [saved, setSaved] = useState(null);
  const [name, setName] = useState('');
  const [open, setOpen] = useState(null);
  const [images, setImages] = useState({});
  const [busy, setBusy] = useState('');
  const [failure, setFailure] = useState('');
  const requested = useRef(new Set());

  // ---- load: the stored wardrobe, then ?outfit= or ?item= on top ----------------------
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const all = await loadBases();
        let start = readStore() || emptyWardrobe('a');
        let look = null;
        const lookId = params.get('outfit');
        const itemId = params.get('item');
        // The fitting room on the first page hands over a base and several items.
        const wearIds = (params.get('wear') || '').split(',').filter(Boolean).slice(0, SLOT_ORDER.length);
        if (lookId) {
          const data = await get(`/api/v1/outfits/${lookId}`);
          look = data.outfit;
          start = fromLook(look);
        }
        if (wearIds.length) {
          const got = await Promise.all(wearIds.map((id) => get(`/api/v1/items/${id}`).then((d) => d.item).catch(() => null)));
          const from = params.get('base');
          start = emptyWardrobe(all.some((b) => b.id === from) ? from : 'a');
          for (const item of got) if (item) start = wear(start, item);
        }
        if (itemId) {
          const { item } = await get(`/api/v1/items/${itemId}`);
          if (!worn(start).length) start = { ...start, baseId: item.model === 'slim' ? 'b' : 'a' };
          start = wear(start, item);
          notice(`${item.name} 입혔어요.`);
        }
        if (!live) return;
        setBases(all);
        setW(start);
        if (look) {
          setSaved(start);
          setName(look.name);
        } else if (start.lookName) {
          setName(start.lookName);
        }
        if (lookId || itemId || wearIds.length) setParams({}, { replace: true });
      } catch (e) {
        if (live) setFailure(e.message);
      }
    })();
    return () => { live = false; };
    // Read the URL once on arrival; later changes come from this page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (w) localStorage.setItem(STORE, JSON.stringify(w));
  }, [w]);

  // Decode every worn item once. One that cannot be read any more (deleted,
  // hidden) is taken off.
  useEffect(() => {
    if (!w) return;
    for (const it of worn(w)) {
      if (requested.current.has(it.id)) continue;
      requested.current.add(it.id);
      loadImage(it.png_url)
        .then((img) => setImages((m) => ({ ...m, [it.id]: img })))
        .catch(() => {
          setW((cur) => takeOff(cur, it.category, it.id));
          notice(`'${it.name}' 의상을 불러오지 못해 벗겼어요.`, 'error');
        });
    }
  }, [w, notice]);

  const base = useMemo(() => bases?.find((b) => b.id === w?.baseId) || bases?.[0], [bases, w]);
  const skin = useMemo(() => {
    if (!base || !w) return null;
    const layers = worn(w).filter((it) => images[it.id])
      .map((it) => ({ category: it.category, model: it.model, image: images[it.id] }));
    return dress(base, layers);
  }, [base, w, images]);

  if (failure) {
    return (
      <div className="empty page-empty">
        <h1>입혀보기를 열 수 없어요</h1>
        <p>{failure}</p>
        <Link className="btn btn-primary" to="/">갤러리로 가기</Link>
      </div>
    );
  }
  if (!skin) return <p className="page-loading">캐릭터를 준비하는 중...</p>;

  const list = worn(w);
  const unchangedLook = Boolean(w.lookId && saved && sameSlots(w, saved));
  const mineLook = Boolean(w.lookId && w.lookMine && user);
  const wornIds = new Set(list.map((it) => it.id));

  const put = (it) => {
    setW((cur) => wear(cur, it));
    if (it.category !== 'accessory') setOpen(null);
  };

  const saveSkin = async () => {
    setBusy('download');
    try {
      if (unchangedLook) {
        await download(`/api/v1/outfits/${w.lookId}/download`, name || 'skin');
      } else {
        const blob = await (await fetch(toDataURL(skin))).blob();
        saveBlob(blob, `${name.trim() || 'skin'}.png`);
        if (list.length) await api('POST', '/api/v1/downloads', { item_ids: list.map((it) => it.id) }).catch(() => {});
      }
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setBusy('');
    }
  };

  const saveLook = async (asNew) => {
    if (!list.length) { notice('코디에 넣을 의상을 하나 이상 입혀 주세요.', 'error'); return; }
    if (!name.trim()) { notice('코디 이름을 입력해 주세요.', 'error'); document.getElementById('look-name')?.focus(); return; }
    if (!user) {
      if (login.google) window.location.href = loginHref(location.pathname);
      else notice('코디를 올리려면 로그인해야 해요. 입힌 옷은 이 브라우저에 남아 있어요.', 'error');
      return;
    }
    setBusy('save');
    try {
      const body = { name, base: w.baseId, slots: toSlots(w) };
      const data = !asNew && mineLook
        ? await api('PUT', `/api/v1/outfits/${w.lookId}`, body)
        : await api('POST', '/api/v1/outfits', body);
      const next = { ...w, lookId: data.outfit.id, lookName: data.outfit.name, lookMine: true };
      setW(next);
      setSaved(next);
      notice(!asNew && mineLook ? '코디를 고쳤어요.' : '코디를 올렸어요.');
      navigate(`/outfits/${data.outfit.id}`);
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setBusy('');
    }
  };

  const reset = () => {
    setW(emptyWardrobe(w.baseId));
    setSaved(null);
    setName('');
  };

  return (
    <div className="dress">
      <div className="dress-stage">
        <PaintViewer image={skin} model={base.model} paintable={false} label="입혀본 캐릭터" />
        <p className="pane-hint">끌어서 돌려 보세요</p>
      </div>

      <div className="dress-panel">
        <h1>입혀보기</h1>
        <p className="lead">부위마다 의상을 하나씩 골라 입혀 보세요. 고르지 않은 부위는 기본 옷을 입어요.</p>

        <label className="field">
          <span>바탕 캐릭터</span>
          <select value={w.baseId} onChange={(e) => setW((cur) => ({ ...cur, baseId: e.target.value }))}>
            {bases.map((b) => <option key={b.id} value={b.id}>{`${b.name} (${b.model === 'slim' ? '얇은 팔' : '보통 팔'})`}</option>)}
          </select>
        </label>

        <ul className="slots">
          {SLOT_ORDER.map((c) => {
            const cat = CATEGORIES[c];
            const items = c === 'accessory' ? w.slots.accessory || [] : w.slots[c] ? [w.slots[c]] : [];
            return (
              <li key={c} className="slot" style={{ '--dye': cat.dye }}>
                <span className="slot-label"><span className="swatch" aria-hidden="true" />{cat.label}</span>
                <div className="slot-items">
                  {items.length === 0 && <span className="slot-empty">{c === 'hat' || c === 'accessory' || c === 'onepiece' ? '없음' : '기본 옷'}</span>}
                  {items.map((it) => (
                    <span key={it.id} className="slot-item">
                      <Link to={`/items/${it.id}`} data-i18n-skip="">{it.name}</Link>
                      <button type="button" className="btn-text" aria-label={`${it.name} 벗기기`} onClick={() => setW((cur) => takeOff(cur, c, it.id))}>벗기기</button>
                    </span>
                  ))}
                </div>
                <button type="button" className="btn btn-quiet slot-pick" aria-expanded={open === c} onClick={() => setOpen(open === c ? null : c)}>
                  {c === 'accessory' && items.length ? '추가' : items.length ? '바꾸기' : '고르기'}
                </button>
              </li>
            );
          })}
        </ul>

        {open && <Chooser key={open} category={open} wornIds={wornIds} onPick={put} onClose={() => setOpen(null)} />}

        <div className="dress-actions">
          <button type="button" className="btn btn-primary" onClick={saveSkin} disabled={busy === 'download'}>
            {busy === 'download' ? '받는 중...' : '스킨 PNG 받기'}
          </button>
          {list.length > 0 && <button type="button" className="btn-text" onClick={reset}>모두 벗기기</button>}
        </div>

        <section className="save-look" aria-labelledby="save-look-title">
          <h2 id="save-look-title">코디로 올리기</h2>
          <p className="quiet-note">지금 입힌 조합을 이름 붙여 올리면 코디 갤러리에 보여요.</p>
          <div className="save-row">
            <label className="field field-name">
              <span>코디 이름</span>
              <input id="look-name" value={name} maxLength={40} placeholder="예: 주말 나들이" onChange={(e) => setName(e.target.value)} />
            </label>
            {mineLook && (
              <button type="button" className="btn" onClick={() => saveLook(false)} disabled={busy === 'save'}>이 코디에 저장</button>
            )}
            <button type="button" className="btn btn-primary" onClick={() => saveLook(true)} disabled={busy === 'save'}>
              {busy === 'save' ? '올리는 중...' : mineLook ? '새 코디로 올리기' : '코디 올리기'}
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
