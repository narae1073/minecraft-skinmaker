import { useRef, useState } from 'react';
import useDialog from '../../useDialog';
import { api } from '../api';
import { useAuth } from '../auth';

const DISMISSED = 'skinmaker.nicknameLater';

// First sign-in gets a placeholder name (user-xxxxxx). Ask once per visit for a
// real one; "나중에" hides it until the next visit.
export default function NicknameDialog() {
  const { user, setUser } = useAuth();
  const [later, setLater] = useState(() => sessionStorage.getItem(DISMISSED) === '1');
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const ref = useRef(null);
  const open = Boolean(user && !user.named && !later);
  const close = () => {
    sessionStorage.setItem(DISMISSED, '1');
    setLater(true);
  };
  useDialog(ref, open, close);
  if (!open) return null;

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      const data = await api('PUT', '/api/v1/me', { name });
      setUser(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="dialog-backdrop">
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="nickname-title" ref={ref} tabIndex={-1}>
        <h2 id="nickname-title">닉네임을 정해 주세요</h2>
        <p>내가 올린 의상과 코디 아래에 이 이름이 보여요. Google 계정 이름은 공개되지 않아요.</p>
        <form onSubmit={save}>
          <label htmlFor="nickname-input">닉네임</label>
          <input
            id="nickname-input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={20}
            autoComplete="nickname"
            placeholder="2~20자"
            aria-describedby={error ? 'nickname-error' : undefined}
          />
          {error && <p id="nickname-error" className="form-error" role="alert">{error}</p>}
          <div className="dialog-actions">
            <button type="button" className="btn btn-quiet" onClick={close}>나중에</button>
            <button type="submit" className="btn btn-primary" disabled={saving || name.trim().length < 2}>
              {saving ? '저장 중...' : '닉네임 저장'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
