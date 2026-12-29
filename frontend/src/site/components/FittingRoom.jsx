import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { dress } from '../../community/compose';
import { paperDoll, patternNet } from '../../community/paperdoll';
import { get } from '../api';
import { CATEGORIES } from '../categories';
import { loadBases, loadImage } from '../editor/images';

// The gallery opens with a paper doll on a cutting mat: the arrows change its
// hair, top, bottom and shoes to outfits people posted, and beside it lie the
// patterns (the texture nets) those outfits are cut from.

const SLOTS = ['hair', 'top', 'bottom', 'shoes'];
// The middle of each slot on the doll, in texels from the top of its canvas.
const HEIGHT = 34;
const MIDDLE = { hair: 5, top: 15, bottom: 24.5, shoes: 31 };
const NET_SCALE = 5;

const random = (n) => Math.floor(Math.random() * n);

function Doll({ skin, model, step }) {
  const ref = useRef(null);
  useEffect(() => {
    const d = paperDoll(skin, model);
    ref.current.getContext('2d').putImageData(new ImageData(d.data, d.width, d.height), 0, 0);
  }, [skin, model]);
  // A new key replays the short tug towards the arrow that was pressed.
  return (
    <div key={step.n} className={`doll${step.dir ? (step.dir > 0 ? ' tug-right' : ' tug-left') : ''}`}>
      <canvas ref={ref} width={18} height={HEIGHT} role="img" aria-label="지금 고른 옷을 입은 캐릭터" />
    </div>
  );
}

// The item's texels on its unfolded net, with chalk cut lines.
function Net({ item, image }) {
  const ref = useRef(null);
  const net = useMemo(() => (image ? patternNet(image, item.category, item.model) : null), [image, item]);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas || !net) return;
    const texels = document.createElement('canvas');
    texels.width = net.width;
    texels.height = net.height;
    texels.getContext('2d').putImageData(new ImageData(net.data, net.width, net.height), 0, 0);
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(texels, 1, 1, net.width * NET_SCALE, net.height * NET_SCALE);
    ctx.strokeStyle = 'rgb(230 242 239 / .75)';
    ctx.setLineDash([4, 3]);
    for (const [x, y, w, h] of net.faces) {
      ctx.strokeRect(x * NET_SCALE + 1.5, y * NET_SCALE + 1.5, w * NET_SCALE - 1, h * NET_SCALE - 1);
    }
  }, [net]);
  return <canvas ref={ref} className="net" width={(net?.width || 32) * NET_SCALE + 2} height={16 * NET_SCALE + 2} aria-hidden="true" />;
}

export default function FittingRoom() {
  const [bases, setBases] = useState(null);
  const [racks, setRacks] = useState({});
  const [on, setOn] = useState({}); // slot -> index into its rack
  const [baseId, setBaseId] = useState('a');
  const [images, setImages] = useState({});
  const [step, setStep] = useState({ n: 0, dir: 0 });
  const asked = useRef(new Set());

  useEffect(() => {
    let live = true;
    // A rack that cannot be read stays empty: the doll keeps its default clothes there.
    const rack = (c) => get(`/api/v1/items?category=${c}&sort=popular&limit=40`).then((d) => d.items).catch(() => []);
    Promise.all([loadBases(), ...SLOTS.map(rack)]).then(([all, ...lists]) => {
      if (!live) return;
      setBases(all);
      setRacks(Object.fromEntries(SLOTS.map((c, i) => [c, lists[i]])));
      setOn(Object.fromEntries(SLOTS.map((c, i) => [c, random(lists[i].length)])));
      setBaseId(all[random(all.length)].id);
    }).catch(() => {});
    return () => { live = false; };
  }, []);

  const want = useCallback((item) => {
    if (!item || asked.current.has(item.id)) return;
    asked.current.add(item.id);
    loadImage(item.png_url).then((img) => setImages((m) => ({ ...m, [item.id]: img }))).catch(() => {});
  }, []);

  // What is worn, and its neighbours, so an arrow answers at once.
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

  const turn = (c, dir) => {
    setOn((cur) => ({ ...cur, [c]: (cur[c] + dir + racks[c].length) % racks[c].length }));
    setStep((s) => ({ n: s.n + 1, dir }));
  };
  const shuffle = () => {
    setOn(Object.fromEntries(SLOTS.map((c) => [c, random(racks[c].length)])));
    setBaseId(bases[random(bases.length)].id);
    setStep((s) => ({ n: s.n + 1, dir: 0 }));
  };
  const canTurn = (c) => (racks[c]?.length || 0) > 1;

  return (
    <section className="fitting bleed mat" aria-labelledby="fitting-title">
      <div className="fitting-in">
        <div className="fitting-copy">
          <h1 id="fitting-title">골라 입히고, 직접 그리는 마크 의상</h1>
          <p>화살표를 눌러 옷을 갈아입혀 보세요. 모두 여기 올라온 의상이에요.</p>
          <div className="fitting-actions">
            <Link className="btn btn-primary" to={worn.length ? `/dress?base=${baseId}&wear=${worn.map((it) => it.id).join(',')}` : '/dress'}>
              이 조합으로 입혀보기
            </Link>
            {SLOTS.some(canTurn) && <button type="button" className="btn" onClick={shuffle}>아무렇게나 섞기</button>}
          </div>
          <a className="fitting-photo" href="/photo">내 사진으로 스킨 만들기</a>
        </div>

        <div className="fitting-doll" aria-busy={!skin}>
          {skin && <Doll skin={skin} model={base.model} step={step} />}
          {skin && SLOTS.filter(canTurn).map((c) => (
            <div key={c} className="turn" role="group" aria-label={CATEGORIES[c].label} style={{ '--at': `${(MIDDLE[c] / HEIGHT) * 100}%` }}>
              <button type="button" onClick={() => turn(c, -1)} aria-label={`이전 ${CATEGORIES[c].label}`}><Arrow /></button>
              <button type="button" onClick={() => turn(c, 1)} aria-label={`다음 ${CATEGORIES[c].label}`}><Arrow flip /></button>
            </div>
          ))}
        </div>

        <ul className="patterns" aria-label="입은 의상의 옷본">
          {worn.map((it) => (
            <li key={it.category}>
              <Link to={`/items/${it.id}`}>
                <Net item={it} image={images[it.id]} />
                <span className="pattern-name" data-i18n-skip="">{it.name}</span>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Arrow({ flip = false }) {
  return (
    <svg viewBox="0 0 8 8" aria-hidden="true" shapeRendering="crispEdges" style={flip ? { transform: 'scaleX(-1)' } : undefined}>
      <path d="M5 0h1v8H5V7H4V6H3V5H2V3h1V2h1V1h1z" fill="currentColor" />
    </svg>
  );
}
