import { useLocation } from 'react-router-dom';
import { loginHref } from '../api';
import { useAuth } from '../auth';
import { useNotice } from './notice';

// For actions that need an account (heart, report): returns true when signed in,
// ``purpose`` completes the sentence, e.g. '하트를 누르려면';
// otherwise sends the visitor to sign in and back to this page.
export default function useLoginGate() {
  const { user, login } = useAuth();
  const location = useLocation();
  const notice = useNotice();
  return (purpose) => {
    if (user) return true;
    if (login.google) {
      window.location.href = loginHref(location.pathname + location.search);
    } else {
      notice(`${purpose} 로그인해야 해요. 로그인은 곧 열려요.`);
    }
    return false;
  };
}
