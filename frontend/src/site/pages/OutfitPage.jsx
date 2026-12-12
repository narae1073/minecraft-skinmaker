import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { i18n } from '../../i18n/index.js';
import { api, download, get } from '../api';
import { CATEGORIES, outfitDye } from '../categories';
import { Figure } from '../components/Card';
import HeartButton from '../components/HeartButton';
import { DownloadIcon } from '../components/Icons';
import { useNotice } from '../components/notice';
import ModerateButton from '../components/ModerateButton';
import ReportForm from '../components/ReportForm';
import Viewer from '../components/Viewer';
import { NotFoundBody } from './NotFound';
import useTitle from '../components/useTitle';

export default function OutfitPage() {
  const { id } = useParams();
  const [state, setState] = useState({ outfit: null, error: null });
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const notice = useNotice();

  useEffect(() => {
    let live = true;
    get(`/api/v1/outfits/${id}`)
      .then((data) => live && setState({ outfit: data.outfit, error: null }))
      .catch((e) => live && setState({ outfit: null, error: e }));
    return () => { live = false; };
  }, [id]);

  const { outfit, error } = state;
  useTitle(outfit?.name || (error ? '코디를 찾을 수 없어요' : null));
  if (error?.status === 404) return <NotFoundBody title="코디를 찾을 수 없어요" />;
  if (error) return <p className="page-error" role="alert">{error.message}</p>;
  if (!outfit) return <p className="page-loading">불러오는 중...</p>;
  const setOutfit = (next) => setState((s) => ({ ...s, outfit: { ...s.outfit, ...next } }));

  const save = async () => {
    setBusy(true);
    try {
      await download(`/api/v1/outfits/${outfit.id}/download`, outfit.name);
      const data = await get(`/api/v1/outfits/${outfit.id}`);
      setOutfit(data.outfit);
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!window.confirm(i18n.t(`'${outfit.name}' 코디를 지울까요? 들어 있는 의상은 그대로 남아요.`))) return;
    try {
      await api('DELETE', `/api/v1/outfits/${outfit.id}`);
      notice('코디를 지웠어요.');
      navigate('/me');
    } catch (e) {
      notice(e.message, 'error');
    }
  };

  return (
    <article className="detail">
      <Viewer skinUrl={outfit.skin_url} model={outfit.model} dye={outfitDye(outfit.slots)}
        label={`${outfit.name} 코디를 입은 캐릭터`} />
      <div className="detail-info">
        <span className="card-tag" style={{ '--dye': outfitDye(outfit.slots) }}>코디</span>
        <h1 data-i18n-skip="">{outfit.name}</h1>
        <p className="byline" data-i18n-skip="">{outfit.owner.name}</p>
        {outfit.hidden && <p className="warn-note">{outfit.mine ? '신고가 쌓여 지금은 나와 관리자에게만 보여요.' : '숨겨진 코디예요. 올린 사람과 관리자에게만 보여요.'}</p>}
        <div className="detail-counts">
          <HeartButton kind="outfits" target={outfit} onChange={setOutfit} size="large" />
          <span className="download-count" aria-label={`다운로드 ${outfit.download_count}회`}>
            <DownloadIcon />
            {outfit.download_count}
          </span>
        </div>
        <div className="detail-actions">
          <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
            {busy ? '받는 중...' : '스킨 PNG 받기'}
          </button>
          <Link className="btn" to={`/dress?outfit=${outfit.id}`}>이 코디로 입혀보기</Link>
        </div>
        <h2 className="worn-title">입은 의상</h2>
        <ul className="worn-list">
          {outfit.items.map((it) => (
            <li key={it.id}>
              <Link to={`/items/${it.id}`}>
                <Figure src={it.thumb_url} dye={CATEGORIES[it.category].dye} alt="" />
                <span className="worn-name" data-i18n-skip="">{it.name}</span>
                <span className="worn-cat">{CATEGORIES[it.category].label}</span>
              </Link>
            </li>
          ))}
        </ul>
        <div className="detail-owner">
          {outfit.mine
            ? <button type="button" className="btn btn-danger" onClick={remove}>삭제</button>
            : (
              <>
                <ReportForm kind="outfits" id={outfit.id} />
                <ModerateButton kind="outfits" target={outfit} onChange={setOutfit} />
              </>
            )}
        </div>
      </div>
    </article>
  );
}
