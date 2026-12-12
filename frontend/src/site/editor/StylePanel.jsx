// The skin editor's style cards: pick hair, a hat, a top... from pictures of
// THIS skin wearing each one (rendered by the server, nothing saved), instead
// of the old editor's dropdowns. A pick re-renders the skin under the drawing.
import { useEffect, useRef, useState } from 'react';
import { jobApi } from '../api';
import { HAT_DEFAULT, STYLE_CATEGORIES, catKeys, styleText } from './styles';
import { renderThumb } from './thumbs';

const HAIR_LENGTHS = ['short', 'medium', 'long', 'very_long'];

// apply(changes, hatColor) -> Promise; epoch changes whenever the skin under the
// cards changes (a pick, the body type), so their pictures are redrawn.
export default function StylePanel({ token, index, model, attributes, enums, hatColor, color, epoch, busy, apply }) {
  const [open, setOpen] = useState(null);
  const [thumbs, setThumbs] = useState({});
  const [failed, setFailed] = useState(null);
  const cache = useRef(new Map());

  useEffect(() => {
    if (!open) return undefined;
    const cat = STYLE_CATEGORIES.find((c) => c.key === open);
    const ck = `${open}|${model}|${epoch}`;
    let live = true;
    const cached = cache.current.get(ck);
    if (cached) {
      setThumbs(cached);
      return undefined;
    }
    setFailed(null);
    (async () => {
      const got = {};
      try {
        for (const key of catKeys(cat)) {
          const data = await jobApi('POST', `/api/v1/jobs/${token}/variants`, { key, index, model });
          for (const v of data.values) {
            got[`${key}|${v.value}`] = await renderThumb(v.skin, v.parts, { model, rows: v.rows, view: cat.view });
            if (live) setThumbs({ ...got });
          }
        }
        cache.current.set(ck, got);
      } catch (e) {
        if (live) setFailed(e.message);
      }
    })();
    return () => { live = false; };
  }, [open, model, epoch, token, index]);

  const cat = STYLE_CATEGORIES.find((c) => c.key === open);
  const pick = (key, value) => {
    if (attributes[key] === value) return;
    const hat = key === 'headwear' && HAT_DEFAULT[value] && !hatColor ? HAT_DEFAULT[value] : undefined;
    apply({ [key]: value }, hat);
  };

  return (
    <section className="side-section styles" aria-labelledby="side-style">
      <h2 id="side-style" className="side-title">스타일</h2>
      <div className="style-cats" role="group" aria-label="스타일 종류">
        {STYLE_CATEGORIES.map((c) => (
          <button key={c.key} type="button" aria-expanded={open === c.key}
            onClick={() => { setThumbs({}); setOpen((o) => (o === c.key ? null : c.key)); }}>
            {c.label}
          </button>
        ))}
      </div>
      {cat && (
        <div className="style-pick" aria-busy={busy}>
          {failed && <p className="form-error">{`미리보기를 만들지 못했어요: ${failed}`}</p>}
          <ul className="style-cards">
            {catKeys(cat).flatMap((key) => (enums[key] || []).map((value) => {
              const url = thumbs[`${key}|${value}`];
              const on = attributes[key] === value;
              return (
                <li key={`${key}|${value}`}>
                  <button type="button" className="style-card" aria-pressed={on} disabled={busy}
                    onClick={() => pick(key, value)}>
                    {url ? <img src={url} alt="" /> : (
                      <span className={`thumb-wait${url === null ? ' is-none' : ''}`} aria-hidden="true">
                        {url === null ? '—' : '…'}
                      </span>
                    )}
                    <span className="style-name">{styleText(key, value)}</span>
                  </button>
                </li>
              );
            }))}
          </ul>
          {open === 'hair_style' && (
            <div className="seg" role="group" aria-label="머리 길이">
              <span className="seg-label">길이</span>
              {HAIR_LENGTHS.filter((v) => (enums.hair_length || []).includes(v)).map((v) => (
                <button key={v} type="button" aria-pressed={attributes.hair_length === v} disabled={busy}
                  onClick={() => pick('hair_length', v)}>{styleText('hair_length', v)}</button>
              ))}
            </div>
          )}
          {open === 'headwear' && HAT_DEFAULT[attributes.headwear] && (
            <button type="button" className="tool" disabled={busy}
              onClick={() => apply({ headwear: attributes.headwear }, color)}>
              <span className="mini-swatch" style={{ background: color }} aria-hidden="true" />
              모자를 지금 색으로
            </button>
          )}
        </div>
      )}
    </section>
  );
}
