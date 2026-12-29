import { Link } from 'react-router-dom';
import { CATEGORIES } from '../categories';
import HeartButton from './HeartButton';
import { DownloadIcon } from './Icons';

// The character, framed to what the category is about (hair: the head, shoes: the
// feet; a look: all of it). The thumbnail holds the front and the back side by
// side; hovering or focusing the card shows the back (CSS shifts the strip).
export function Figure({ src, alt, cut = 'look' }) {
  return (
    <div className={`figure cut-${cut}`}>
      <img src={src} alt={alt} loading="lazy" draggable="false" />
    </div>
  );
}

export default function Card({ kind, target, onChange }) {
  const isItem = kind === 'items';
  return (
    <article className="card">
      <Link className="card-link" to={`/${kind}/${target.id}`}>
        <Figure src={target.thumb_url} alt={`${target.name} 앞모습과 뒷모습`} cut={isItem ? target.category : 'look'} />
        <h3 className="card-name" data-i18n-skip="">{target.name}</h3>
      </Link>
      <div className="card-meta">
        {isItem && <span className="card-tag">{CATEGORIES[target.category]?.label}</span>}
        <span className="card-owner" data-i18n-skip="">{target.owner.name}</span>
        {target.download_count > 0 && (
          <span className="download-count" aria-label={`다운로드 ${target.download_count}회`}>
            <DownloadIcon />
            {target.download_count}
          </span>
        )}
        {target.hidden && <span className="card-hidden">숨겨짐</span>}
      </div>
      <HeartButton kind={kind} target={target} onChange={onChange} />
    </article>
  );
}
