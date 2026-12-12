import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { get } from '../api';
import { CATEGORIES, CATEGORY_LIST, SORTS } from '../categories';
import Card from '../components/Card';
import useTitle from '../components/useTitle';

const COPY = {
  items: { title: '모두가 그린 마크 의상', lead: '마음에 드는 의상에 하트를 누르고, PNG로 받아 바로 입어 보세요.',
    empty: '아직 올라온 의상이 없어요. 첫 의상을 그려 보세요.' },
  outfits: { title: '맞춰 입은 코디', lead: '여러 의상을 한 캐릭터에 입힌 조합이에요.',
    empty: '아직 올라온 코디가 없어요.' },
};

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

  return (
    <section className="gallery" aria-labelledby="gallery-title">
      <div className="gallery-head">
        <h1 id="gallery-title">{copy.title}</h1>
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
        <div className="empty">
          <p>{category ? `${CATEGORIES[category].label} 카테고리에는 아직 의상이 없어요.` : copy.empty}</p>
          {kind === 'items' && <Link className="btn btn-primary" to="/create">의상 만들기</Link>}
        </div>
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
  );
}
