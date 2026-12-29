import { Link } from 'react-router-dom';
import { CATEGORIES, outfitDye } from '../categories';
import HeartButton from './HeartButton';
import { DownloadIcon } from './Icons';

// A swatch of the category's cloth with the character on it, framed to what the
// category is about (hair: the head, shoes: the feet; a look: all of it). The
// thumbnail holds the front and the back side by side; hovering or focusing the
// card turns the character around (CSS shifts the strip).
export function Figure({ src, dye, alt, cut = 'look' }) {
  return (
    <div className={`figure cut-${cut}`} style={{ '--dye': dye }}>
      <img src={src} alt={alt} loading="lazy" draggable="false" />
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
        <Figure src={target.thumb_url} dye={dye} alt={`${target.name} 앞모습과 뒷모습`} cut={isItem ? target.category : 'look'} />
        <h3 className="card-name" data-i18n-skip="">{target.name}</h3>
      </Link>
      <div className="card-meta">
        <span className="card-tag">{label}</span>
        <span className="card-owner" data-i18n-skip="">{target.owner.name}</span>
      </div>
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
