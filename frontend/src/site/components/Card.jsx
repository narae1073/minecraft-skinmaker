import { Link } from 'react-router-dom';
import { CATEGORIES, outfitDye } from '../categories';
import HeartButton from './HeartButton';
import { DownloadIcon } from './Icons';

// A character standing on a floor tinted by its category. The thumbnail holds
// the front and the back side by side; hovering or focusing the card turns the
// character around (CSS shifts the strip).
export function Figure({ src, dye, alt, large = false }) {
  return (
    <div className={`figure${large ? ' figure-large' : ''}`} style={{ '--dye': dye }}>
      <div className="figure-sprite">
        <img src={src} alt={alt} loading="lazy" draggable="false" />
      </div>
    </div>
  );
}

export default function Card({ kind, target, onChange }) {
  const isItem = kind === 'items';
  const dye = isItem ? CATEGORIES[target.category]?.dye : outfitDye(target.slots);
  const label = isItem ? CATEGORIES[target.category]?.label : '코디';
  return (
    <article className="card">
      <Link className="card-link" to={`/${kind}/${target.id}`}>
        <Figure src={target.thumb_url} dye={dye} alt={`${target.name} 앞모습과 뒷모습`} />
        <h3 className="card-name" data-i18n-skip="">{target.name}</h3>
      </Link>
      <p className="card-meta">
        <span className="card-tag" style={{ '--dye': dye }}>{label}</span>
        <span className="card-owner" data-i18n-skip="">{target.owner.name}</span>
      </p>
      <div className="card-counts">
        <HeartButton kind={kind} target={target} onChange={onChange} />
        <span className="download-count" aria-label={`다운로드 ${target.download_count}회`}>
          <DownloadIcon />
          {target.download_count}
        </span>
        {target.hidden && <span className="card-hidden">숨겨짐</span>}
      </div>
    </article>
  );
}
