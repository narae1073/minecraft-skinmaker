import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { i18n } from '../../i18n/index.js';
import { api, download, get } from '../api';
import { CATEGORIES } from '../categories';
import HeartButton from '../components/HeartButton';
import { DownloadIcon } from '../components/Icons';
import { useNotice } from '../components/notice';
import ModerateButton from '../components/ModerateButton';
import ReportForm from '../components/ReportForm';
import Viewer from '../components/Viewer';
import { NotFoundBody } from './NotFound';
import useTitle from '../components/useTitle';

export default function ItemPage() {
  const { id } = useParams();
  const [state, setState] = useState({ item: null, error: null });
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const notice = useNotice();

  useEffect(() => {
    let live = true;
    get(`/api/v1/items/${id}`)
      .then((data) => live && setState({ item: data.item, error: null }))
      .catch((e) => live && setState({ item: null, error: e }));
    return () => { live = false; };
  }, [id]);

  const { item, error } = state;
  useTitle(item?.name || (error ? '의상을 찾을 수 없어요' : null));
  if (error?.status === 404) return <NotFoundBody title="의상을 찾을 수 없어요" />;
  if (error) return <p className="page-error" role="alert">{error.message}</p>;
  if (!item) return <p className="page-loading">불러오는 중...</p>;

  const cat = CATEGORIES[item.category];
  const setItem = (next) => setState((s) => ({ ...s, item: next }));

  const save = async () => {
    setBusy(true);
    try {
      await download(`/api/v1/items/${item.id}/download`, item.name);
      const data = await get(`/api/v1/items/${item.id}`);
      setItem(data.item);
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!window.confirm(i18n.t(`'${item.name}' 의상을 지울까요? 이 의상이 들어간 코디에서도 빠져요.`))) return;
    try {
      await api('DELETE', `/api/v1/items/${item.id}`);
      notice('의상을 지웠어요.');
      navigate('/me');
    } catch (e) {
      notice(e.message, 'error');
    }
  };

  return (
    <article className="detail">
      <Viewer skinUrl={item.skin_url} model={item.model} dye={cat.dye} label={`${item.name} 의상을 입은 캐릭터`} />
      <div className="detail-info">
        <Link className="card-tag" style={{ '--dye': cat.dye }} to={`/?category=${item.category}`}>{cat.label}</Link>
        <h1 data-i18n-skip="">{item.name}</h1>
        <p className="byline" data-i18n-skip="">{item.owner.name}</p>
        {item.hidden && <p className="warn-note">{item.mine ? '신고가 쌓여 지금은 나와 관리자에게만 보여요.' : '숨겨진 의상이에요. 올린 사람과 관리자에게만 보여요.'}</p>}
        <div className="detail-counts">
          <HeartButton kind="items" target={item} onChange={setItem} size="large" />
          <span className="download-count" aria-label={`다운로드 ${item.download_count}회`}>
            <DownloadIcon />
            {item.download_count}
          </span>
        </div>
        <div className="detail-actions">
          <button type="button" className="btn btn-primary" onClick={save} disabled={busy}>
            {busy ? '받는 중...' : '스킨 PNG 받기'}
          </button>
          <Link className="btn" to={`/dress?item=${item.id}`}>입혀보기</Link>
        </div>
        <p className="quiet-note">{`PNG는 이 의상을 기본 ${item.model === 'slim' ? 'B' : 'A'} 캐릭터에 입힌 스킨이에요.`}</p>
        <div className="detail-owner">
          {item.mine ? (
            <>
              <Link className="btn" to={`/items/${item.id}/edit`}>수정</Link>
              <button type="button" className="btn btn-danger" onClick={remove}>삭제</button>
            </>
          ) : (
            <>
              <ReportForm kind="items" id={item.id} />
              <ModerateButton kind="items" target={item} onChange={setItem} />
            </>
          )}
        </div>
      </div>
    </article>
  );
}
