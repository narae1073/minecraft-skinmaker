import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, get } from '../api';
import { useAuth } from '../auth';
import { Figure } from '../components/Card';
import { useNotice } from '../components/notice';
import useTitle from '../components/useTitle';

const PATH = { item: 'items', outfit: 'outfits' };

// Moderation: what was reported, hide/restore it, ban/unban its author.
export default function AdminPage() {
  const { loading, user } = useAuth();
  const notice = useNotice();
  const [reports, setReports] = useState(null);
  const [banned, setBanned] = useState([]);
  const [error, setError] = useState('');
  useTitle('관리');

  const load = useCallback(async () => {
    try {
      const [r, b] = await Promise.all([get('/api/v1/admin/reports'), get('/api/v1/admin/banned')]);
      setReports(r.reports);
      setBanned(b.users);
      setError('');
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    if (!user?.admin) return undefined;
    let live = true;
    Promise.all([get('/api/v1/admin/reports'), get('/api/v1/admin/banned')])
      .then(([r, b]) => { if (live) { setReports(r.reports); setBanned(b.users); } })
      .catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [user]);

  if (loading) return <p className="page-loading">불러오는 중...</p>;
  if (!user?.admin) {
    return (
      <div className="empty page-empty">
        <h1>관리자만 볼 수 있어요</h1>
        <Link className="btn btn-primary" to="/">갤러리로 가기</Link>
      </div>
    );
  }

  const act = async (fn, done) => {
    try {
      await fn();
      notice(done);
      await load();
    } catch (e) {
      notice(e.message, 'error');
    }
  };
  const hide = (r, hidden) => act(
    () => api('POST', `/api/v1/admin/${PATH[r.type]}/${r.id}/hidden`, { hidden }),
    hidden ? '숨겼어요.' : '다시 보이게 했어요. 신고 기록도 지웠어요.',
  );
  const ban = (owner, on) => {
    if (on && !window.confirm(`${owner.name} 님을 차단할까요? 올린 의상과 코디가 모두 숨겨지고 로그인이 끊겨요.`)) return;
    act(() => api('POST', `/api/v1/admin/users/${owner.id}/banned`, { banned: on }), on ? '차단했어요.' : '차단을 풀었어요.');
  };

  return (
    <div className="admin">
      <h1>관리</h1>
      {error && <p className="page-error" role="alert">{error}</p>}

      <section aria-labelledby="reports-title">
        <h2 id="reports-title">신고된 것</h2>
        <p className="quiet-note">{`신고가 ${5}번 쌓이면 자동으로 숨겨져요. 다시 보이게 하면 신고 기록이 지워져요.`}</p>
        {reports && reports.length === 0 && <p className="empty">신고된 의상이나 코디가 없어요.</p>}
        <ul className="report-list">
          {(reports || []).map((r) => (
            <li key={`${r.type}-${r.id}`} className="report-row">
              <Link to={`/${PATH[r.type]}/${r.id}`} className="report-thumb" aria-label={`${r.name} 보기`}>
                <Figure src={`/api/v1/${PATH[r.type]}/${r.id}/thumb`} dye="#8b8b8b" alt="" />
              </Link>
              <div className="report-body">
                <p className="report-title">
                  <Link to={`/${PATH[r.type]}/${r.id}`} data-i18n-skip="">{r.name}</Link>
                  <span className="quiet-note">{r.type === 'item' ? '의상' : '코디'}</span>
                  {r.hidden && <span className="card-hidden">숨겨짐</span>}
                </p>
                <p className="quiet-note">
                  {`신고 ${r.report_count}회 · 올린 사람 `}<span data-i18n-skip="">{r.owner.name}</span>
                </p>
                {r.reasons.length > 0 && (
                  <ul className="reasons" data-i18n-skip="">
                    {r.reasons.map((reason, i) => <li key={i}>{reason}</li>)}
                  </ul>
                )}
                <div className="row-actions">
                  {r.hidden
                    ? <button type="button" className="btn" onClick={() => hide(r, false)}>다시 보이게</button>
                    : <button type="button" className="btn" onClick={() => hide(r, true)}>숨기기</button>}
                  <button type="button" className="btn btn-danger" onClick={() => ban(r.owner, true)}>올린 사람 차단</button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="banned-title">
        <h2 id="banned-title">차단한 사용자</h2>
        {banned.length === 0 && <p className="empty">차단한 사용자가 없어요.</p>}
        <ul className="banned-list">
          {banned.map((u) => (
            <li key={u.id}>
              <span data-i18n-skip="">{u.name}</span>
              <button type="button" className="btn btn-quiet" onClick={() => ban(u, false)}>차단 풀기</button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
