import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, get, loginHref } from '../api';
import { useAuth } from '../auth';
import Card from '../components/Card';
import { useNotice } from '../components/notice';
import useTitle from '../components/useTitle';

const TABS = [
  { id: 'mine-items', label: '내 의상', kind: 'items', query: 'owner=me', empty: '아직 올린 의상이 없어요.' },
  { id: 'mine-outfits', label: '내 코디', kind: 'outfits', query: 'owner=me', empty: '아직 올린 코디가 없어요.' },
  { id: 'hearted-items', label: '하트한 의상', kind: 'items', query: 'hearted=1', empty: '하트를 누른 의상이 여기에 모여요.' },
  { id: 'hearted-outfits', label: '하트한 코디', kind: 'outfits', query: 'hearted=1', empty: '하트를 누른 코디가 여기에 모여요.' },
];

function List({ tab }) {
  const [state, setState] = useState({ list: [], next: null, loading: true, error: '' });
  const load = useCallback(async (cursor) => {
    setState((s) => ({ ...s, loading: true, error: '' }));
    try {
      const data = await get(`/api/v1/${tab.kind}?${tab.query}&sort=new&limit=24${cursor ? `&cursor=${cursor}` : ''}`);
      setState((s) => ({ list: cursor ? [...s.list, ...data[tab.kind]] : data[tab.kind], next: data.next, loading: false, error: '' }));
    } catch (e) {
      setState((s) => ({ ...s, loading: false, error: e.message }));
    }
  }, [tab]);
  useEffect(() => { load(null); }, [load]);
  const replace = (u) => setState((s) => ({ ...s, list: s.list.map((t) => (t.id === u.id ? u : t)) }));

  if (state.error) return <p className="page-error" role="alert">{state.error}</p>;
  if (!state.loading && !state.list.length) {
    return (
      <div className="empty">
        <p>{tab.empty}</p>
        {tab.id === 'mine-items' && <Link className="btn btn-primary" to="/create">의상 만들기</Link>}
        {tab.id.startsWith('hearted') && <Link className="btn" to={tab.kind === 'items' ? '/' : '/outfits'}>갤러리 둘러보기</Link>}
      </div>
    );
  }
  return (
    <>
      <div className="grid" aria-busy={state.loading}>
        {state.list.map((t) => <Card key={t.id} kind={tab.kind} target={t} onChange={replace} />)}
      </div>
      {state.next !== null && (
        <div className="more">
          <button type="button" className="btn" disabled={state.loading} onClick={() => load(state.next)}>더 보기</button>
        </div>
      )}
    </>
  );
}

function Account() {
  const { user, setUser, logout } = useAuth();
  const [name, setName] = useState(user.name);
  const [error, setError] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const notice = useNotice();
  const navigate = useNavigate();

  const rename = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const data = await api('PUT', '/api/v1/me', { name });
      setUser(data.user);
      notice('닉네임을 바꿨어요.');
    } catch (err) {
      setError(err.message);
    }
  };
  const remove = async () => {
    try {
      await api('DELETE', '/api/v1/me', { confirm: true });
      setUser(null);
      notice('계정을 삭제했어요.');
      navigate('/');
    } catch (err) {
      notice(err.message, 'error');
    }
  };

  return (
    <section className="account" aria-labelledby="account-title">
      <h2 id="account-title">계정</h2>
      <form className="rename" onSubmit={rename}>
        <label htmlFor="rename-input">닉네임</label>
        <input id="rename-input" value={name} maxLength={20} onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="btn" disabled={name.trim() === user.name || name.trim().length < 2}>바꾸기</button>
        {error && <p className="form-error" role="alert">{error}</p>}
      </form>
      <div className="account-actions">
        {user.admin && <Link className="btn" to="/admin">관리 페이지</Link>}
        <button type="button" className="btn btn-quiet" onClick={async () => { await logout(); navigate('/'); }}>로그아웃</button>
        {!confirmDelete
          ? <button type="button" className="btn-text danger" onClick={() => setConfirmDelete(true)}>계정 삭제</button>
          : (
            <div className="confirm-delete" role="alert">
              <p>내 의상, 코디, 하트, 신고 기록이 모두 지워지고 되돌릴 수 없어요.</p>
              <button type="button" className="btn btn-quiet" onClick={() => setConfirmDelete(false)}>취소</button>
              <button type="button" className="btn btn-danger" onClick={remove}>계정과 모든 기록 삭제</button>
            </div>
          )}
      </div>
    </section>
  );
}

export default function MyPage() {
  const { loading, user, login } = useAuth();
  const [tab, setTab] = useState(TABS[0]);
  useTitle('내 페이지');
  if (loading) return <p className="page-loading">불러오는 중...</p>;
  if (!user) {
    return (
      <div className="empty page-empty">
        <h1>로그인하면 내 의상을 모아 볼 수 있어요</h1>
        {login.google
          ? <a className="btn btn-primary" href={loginHref('/me')}>Google로 로그인</a>
          : <p>로그인은 곧 열려요.</p>}
      </div>
    );
  }
  return (
    <div className="mypage">
      <h1 data-i18n-skip="">{user.name}</h1>
      <div className="tabs" role="group" aria-label="내 목록">
        {TABS.map((t) => (
          <button key={t.id} type="button" aria-pressed={tab.id === t.id} onClick={() => setTab(t)}>
            {t.label}
          </button>
        ))}
      </div>
      <section aria-label={tab.label}>
        <List key={tab.id} tab={tab} />
      </section>
      <Account />
    </div>
  );
}
