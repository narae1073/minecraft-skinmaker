import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { get } from '../api';
import { CATEGORIES, CATEGORY_LIST, SORTS, outfitDye } from '../categories';
import Card, { Figure } from '../components/Card';
import FittingRoom from '../components/FittingRoom';
import useTitle from '../components/useTitle';

const COPY = {
  items: { title: '모두가 그린 의상', lead: '마음에 드는 의상에 하트를 누르고, PNG로 받아 바로 입어 보세요.',
    empty: '아직 올라온 의상이 없어요. 첫 의상을 그려 보세요.' },
  outfits: { title: '맞춰 입은 코디', lead: '여러 의상을 한 캐릭터에 입힌 조합이에요.',
    empty: '아직 올라온 코디가 없어요. 입혀보기에서 의상을 골라 첫 코디를 올려 보세요.' },
};

const QUICK = ['hair', 'top', 'bottom', 'shoes'];

// An empty gallery is the first thing a new visitor sees: instead of "nothing
// here", the three ways in, and the default clothes to start drawing from.
function StartPanel() {
  return (
    <section className="start-panel" aria-labelledby="start-title">
      <div className="start-bases" aria-hidden="true">
        <img src="/api/v1/bases/a/thumb" alt="" />
        <img src="/api/v1/bases/b/thumb" alt="" />
      </div>
      <div className="start-body">
        <h2 id="start-title">아직 올라온 의상이 없어요. 첫 의상을 올려 보세요!</h2>
        <ul className="start-ways">
          <li>
            <a className="start-way" href="/photo">
              <span className="start-way-title">사진으로 스킨 만들기</span>
              <span>사진 한 장으로 내 캐릭터 스킨을 만들고, 에디터에서 다듬어요.</span>
            </a>
          </li>
          <li>
            <Link className="start-way" to="/create">
              <span className="start-way-title">의상 그리기</span>
              <span>기본 옷에서 시작해 픽셀로 칠하고, 갤러리에 올려요.</span>
            </Link>
          </li>
          <li>
            <Link className="start-way" to="/dress">
              <span className="start-way-title">입혀보기</span>
              <span>기본 캐릭터에 옷을 바꿔 입혀 보고, 코디로 올려요.</span>
            </Link>
          </li>
        </ul>
        <div className="start-quick">
          <span>기본 옷에서 바로 그리기</span>
          {QUICK.map((id) => (
            <Link key={id} className="chip" style={{ '--dye': CATEGORIES[id].dye }} to={`/create?category=${id}`}>
              <span className="swatch" aria-hidden="true" />
              {CATEGORIES[id].label}
            </Link>
          ))}
        </div>
      </div>
    </section>
  );
}

// A few looks standing in line, between the fitting room and the outfits.
function LooksLine() {
  const [looks, setLooks] = useState([]);
  useEffect(() => {
    let live = true;
    get('/api/v1/outfits?sort=popular&limit=6').then((d) => live && setLooks(d.outfits)).catch(() => {});
    return () => { live = false; };
  }, []);
  if (!looks.length) return null;
  return (
    <section className="looks-line" aria-labelledby="looks-title">
      <div className="section-head">
        <h2 id="looks-title">맞춰 입은 코디</h2>
        <Link to="/outfits">코디 전체 보기</Link>
      </div>
      <ul>
        {looks.map((t) => (
          <li key={t.id}>
            <Link to={`/outfits/${t.id}`}>
              <Figure src={t.thumb_url} dye={outfitDye(t.slots)} alt="" cut="line" />
              <span data-i18n-skip="">{t.name}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function Gallery({ kind }) {
  useTitle(kind === 'outfits' ? '코디 갤러리' : null);
  const [params, setParams] = useSearchParams();
  const category = kind === 'items' ? params.get('category') || '' : '';
  const sort = SORTS.some((s) => s.id === params.get('sort')) ? params.get('sort') : 'popular';
  const [state, setState] = useState({ list: [], next: null, loading: true, error: '' });

  const load = useCallback(async (cursor) => {
    setState((s) => ({ ...s, loading: true, error: '' }));
    const q = new URLSearchParams({ sort, limit: '24' });
    if (category) q.set('category', category);
    if (cursor) q.set('cursor', String(cursor));
    try {
      const data = await get(`/api/v1/${kind}?${q}`);
      const page = data[kind];
      setState((s) => ({ list: cursor ? [...s.list, ...page] : page, next: data.next, loading: false, error: '' }));
    } catch (e) {
      setState((s) => ({ ...s, loading: false, error: e.message }));
    }
  }, [kind, sort, category]);

  useEffect(() => { load(null); }, [load]);

  const setParam = (key, value) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    setParams(next, { replace: true });
  };
  const replace = (updated) => setState((s) => ({ ...s, list: s.list.map((t) => (t.id === updated.id ? updated : t)) }));
  const copy = COPY[kind];
  // A link to one category lands on its outfits, not on the fitting room.
  const [toCategory] = useState(Boolean(category));
  const front = kind === 'items' && !(toCategory && category);
  const Title = front ? 'h2' : 'h1';

  return (
    <>
      {front && <FittingRoom />}
      {front && <LooksLine />}
      <section className="gallery" aria-labelledby="gallery-title">
        <div className="gallery-head">
          <Title id="gallery-title">{copy.title}</Title>
          <p className="lead">{copy.lead}</p>
        </div>
        <div className="filters">
          {kind === 'items' && (
            <div className="chips" role="group" aria-label="카테고리">
              <button type="button" className="chip" aria-pressed={!category} onClick={() => setParam('category', '')}>
                전체
              </button>
              {CATEGORY_LIST.map((id) => (
                <button
                  key={id}
                  type="button"
                  className="chip"
                  style={{ '--dye': CATEGORIES[id].dye }}
                  aria-pressed={category === id}
                  onClick={() => setParam('category', id)}
                >
                  <span className="swatch" aria-hidden="true" />
                  {CATEGORIES[id].label}
                </button>
              ))}
            </div>
          )}
          <div className="sorts" role="group" aria-label="정렬">
            {SORTS.map((s) => (
              <button key={s.id} type="button" aria-pressed={sort === s.id} onClick={() => setParam('sort', s.id)}>
                {s.label}
              </button>
            ))}
          </div>
        </div>

        {state.error && (
          <div className="empty" role="alert">
            <p>{state.error}</p>
            <button type="button" className="btn" onClick={() => load(null)}>다시 불러오기</button>
          </div>
        )}
        {!state.error && !state.loading && state.list.length === 0 && (
          kind === 'items' && !category ? <StartPanel /> : (
            <div className="empty">
              <p>{category ? `${CATEGORIES[category].label} 카테고리에는 아직 의상이 없어요.` : copy.empty}</p>
              {kind === 'items'
                ? <Link className="btn btn-primary" to={`/create?category=${category}`}>{`${CATEGORIES[category].label} 그리기`}</Link>
                : <Link className="btn btn-primary" to="/dress">입혀보기</Link>}
            </div>
          )
        )}
        <div className="grid" aria-busy={state.loading}>
          {state.list.map((t) => <Card key={t.id} kind={kind} target={t} onChange={replace} />)}
        </div>
        {state.next !== null && !state.error && (
          <div className="more">
            <button type="button" className="btn" disabled={state.loading} onClick={() => load(state.next)}>
              {state.loading ? '불러오는 중...' : '더 보기'}
            </button>
          </div>
        )}
      </section>
    </>
  );
}
