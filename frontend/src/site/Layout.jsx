import { useEffect } from 'react';
import { Link, NavLink, Outlet, useLocation, useSearchParams } from 'react-router-dom';
import LangToggle from '../components/LangToggle';
import { LOGIN_ERRORS } from './categories';
import LoginButton from './components/LoginButton';
import NicknameDialog from './components/NicknameDialog';
import { useNotice } from './components/notice';

export default function Layout() {
  const [params, setParams] = useSearchParams();
  const notice = useNotice();
  const location = useLocation();

  // The sign-in callback returns with ?login_error=<code> when it failed.
  useEffect(() => {
    const code = params.get('login_error');
    if (!code) return;
    notice(LOGIN_ERRORS[code] || '로그인하지 못했어요. 다시 시도해 주세요.', 'error');
    const next = new URLSearchParams(params);
    next.delete('login_error');
    setParams(next, { replace: true });
  }, [params, setParams, notice]);

  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname]);

  return (
    <div className="site">
      <a className="skip-link" href="#site-main">본문으로 건너뛰기</a>
      <header className="topbar">
        <Link className="brand" to="/">스킨메이커</Link>
        <nav className="topnav" aria-label="갤러리">
          <NavLink to="/" end>의상</NavLink>
          <NavLink to="/outfits">코디</NavLink>
          <NavLink to="/dress">입혀보기</NavLink>
        </nav>
        <div className="topbar-actions">
          <a className="photo-link" href="/photo">사진으로 만들기</a>
          <Link className="btn btn-primary" to="/create">의상 만들기</Link>
          <LoginButton />
        </div>
      </header>
      <main id="site-main" tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="site-footer">
        <a className="footer-photo" href="/photo">사진으로 만들기</a>
        <a href="/privacy">개인정보처리방침</a>
        <LangToggle />
      </footer>
      <NicknameDialog />
    </div>
  );
}
