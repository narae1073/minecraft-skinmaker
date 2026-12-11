import { Link, useLocation } from 'react-router-dom';
import { i18n } from '../../i18n/index.js';
import { api, loginHref } from '../api';
import { useAuth } from '../auth';
import { useNotice } from './notice';

export default function LoginButton() {
  const { loading, user, login, refresh } = useAuth();
  const location = useLocation();
  const notice = useNotice();
  if (loading) return <span className="login-slot" aria-hidden="true" />;
  if (user) {
    return <Link className="login-slot me-link" to="/me" data-i18n-skip="">{user.name}</Link>;
  }
  if (login.google) {
    return <a className="login-slot login-link" href={loginHref(location.pathname + location.search)}>로그인</a>;
  }
  if (login.dev) {
    const devLogin = async () => {
      const sub = window.prompt(i18n.t('개발용 로그인: 아무 이름이나 입력하세요'), 'tester');
      if (!sub) return;
      try {
        await api('POST', '/api/v1/auth/dev', { sub });
        await refresh();
      } catch (e) {
        notice(e.message, 'error');
      }
    };
    return <button type="button" className="login-slot login-link" onClick={devLogin}>개발용 로그인</button>;
  }
  return <span className="login-slot login-off">로그인 준비 중</span>;
}
