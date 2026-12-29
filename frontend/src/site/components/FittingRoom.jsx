import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { dress } from '../../community/compose';
import { paperDoll } from '../../community/paperdoll';
import { get } from '../api';
import { CATEGORIES } from '../categories';
import { loadBases, loadImage } from '../editor/images';

// Dress a character in posted outfits, one row per part.

const SLOTS = ['hair', 'hat', 'top', 'bottom', 'shoes', 'accessory'];
const OPTIONAL = new Set(['hat', 'accessory']);

const random = (n) => Math.floor(Math.random() * n);

function Doll({ skin, model }) {
  const ref = useRef(null);
  useEffect(() => {
    const d = paperDoll(skin, model);
    ref.current.getContext('2d').putImageData(new ImageData(d.data, d.width, d.height), 0, 0);
  }, [skin, model]);
  return <canvas ref={ref} className="doll" width={18} height={34} role="img" aria-label="지금 고른 옷을 입은 캐릭터" />;
}

function Chevron({ next = false }) {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true">
      <path d={next ? 'M6 3l5 5-5 5' : 'M10 3L5 8l5 5'} fill="none" stroke="currentColor" strokeWidth="2" />
    </svg>
  );
}

export default function FittingRoom() {
  const [bases, setBases] = useState(null);
  const [racks, setRacks] = useState({}); // slot -> items; null stands for "nothing on"
  const [on, setOn] = useState({}); // slot -> index into its rack
  const [baseId, setBaseId] = useState('a');
  const [images, setImages] = useState({});
  const asked = useRef(new Set());

  useEffect(() => {
    let live = true;
    // A rack that cannot be read stays empty: the character keeps its default clothes there.
    const rack = (c) => get(`/api/v1/items?category=${c}&sort=popular&limit=40`)
      .then((d) => (OPTIONAL.has(c) ? [null, ...d.items] : d.items)).catch(() => []);
    Promise.all([loadBases(), ...SLOTS.map(rack)]).then(([all, ...lists]) => {
      if (!live) return;
      setBases(all);
      setRacks(Object.fromEntries(SLOTS.map((c, i) => [c, lists[i]])));
      setOn(Object.fromEntries(SLOTS.map((c, i) => [c, OPTIONAL.has(c) ? 0 : random(lists[i].length)])));
      setBaseId(all[random(all.length)].id);
    }).catch(() => {});
    return () => { live = false; };
  }, []);

  const want = useCallback((item) => {
    if (!item || asked.current.has(item.id)) return;
    asked.current.add(item.id);
    loadImage(item.png_url).then((img) => setImages((m) => ({ ...m, [item.id]: img }))).catch(() => {});
  }, []);

  // What is worn, and its neighbours, so a button answers at once.
  useEffect(() => {
    for (const c of SLOTS) {
      const list = racks[c] || [];
      for (const d of [0, 1, -1]) want(list[(on[c] + d + list.length) % list.length]);
    }
  }, [racks, on, want]);

  const worn = useMemo(() => SLOTS.map((c) => racks[c]?.[on[c]]).filter(Boolean), [racks, on]);
  const base = bases?.find((b) => b.id === baseId);
  const skin = useMemo(() => (base ? dress(base, worn.filter((it) => images[it.id])
    .map((it) => ({ category: it.category, model: it.model, image: images[it.id] }))) : null), [base, worn, images]);

  const turn = (c, by) => setOn((cur) => ({ ...cur, [c]: (cur[c] + by + racks[c].length) % racks[c].length }));
  const shuffle = () => {
    setOn(Object.fromEntries(SLOTS.map((c) => [c, random(racks[c].length)])));
    setBaseId(bases[random(bases.length)].id);
  };

  return (
    <section className="fitting" aria-labelledby="fitting-title">
      <div className="fitting-doll" aria-busy={!skin}>{skin && <Doll skin={skin} model={base.model} />}</div>
      <div className="fitting-side">
        <h1 id="fitting-title">옷을 골라 입혀 보세요</h1>
        <ul className="picks">
          {SLOTS.map((c) => {
            const { label } = CATEGORIES[c];
            const list = racks[c] || [];
            const item = list[on[c]];
            return (
              <li key={c} role="group" aria-label={label}>
                <span className="pick-label">{label}</span>
                <button type="button" onClick={() => turn(c, -1)} disabled={list.length < 2} aria-label={`이전 ${label}`}><Chevron /></button>
                <span className="pick-name">
                  {item ? <Link to={`/items/${item.id}`} data-i18n-skip="">{item.name}</Link> : bases && (OPTIONAL.has(c) ? '없음' : '기본 옷')}
                </span>
                <button type="button" onClick={() => turn(c, 1)} disabled={list.length < 2} aria-label={`다음 ${label}`}><Chevron next /></button>
              </li>
            );
          })}
        </ul>
        <div className="fitting-actions">
          <Link className="btn btn-primary" to={worn.length ? `/dress?base=${baseId}&wear=${worn.map((it) => it.id).join(',')}` : '/dress'}>
            이대로 입혀보기
          </Link>
          <button type="button" className="btn" onClick={shuffle} disabled={!bases}>무작위</button>
        </div>
      </div>
    </section>
  );
}
