import { useState } from 'react';
import { api } from '../api';
import { HeartIcon } from './Icons';
import { useNotice } from './notice';
import useLoginGate from './useLoginGate';

// Heart toggle with the count beside it. Updates at once and rolls back if the
// server says no.
export default function HeartButton({ kind, target, onChange, size = 'small' }) {
  const [busy, setBusy] = useState(false);
  const gate = useLoginGate();
  const notice = useNotice();
  const on = Boolean(target.hearted);

  const toggle = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (busy || !gate('하트를 누르려면')) return;
    const next = { ...target, hearted: !on, heart_count: target.heart_count + (on ? -1 : 1) };
    onChange(next);
    setBusy(true);
    try {
      const data = await api(on ? 'DELETE' : 'POST', `/api/v1/${kind}/${target.id}/heart`);
      onChange({ ...next, hearted: data.hearted, heart_count: data.heart_count });
    } catch (err) {
      onChange(target);
      notice(err.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <button
      type="button"
      className={`heart-btn heart-${size}${on ? ' is-on' : ''}`}
      aria-pressed={on}
      aria-label={on ? `하트 취소, 하트 ${target.heart_count}개` : `하트 누르기, 하트 ${target.heart_count}개`}
      onClick={toggle}
    >
      <HeartIcon filled={on} />
      {(size === 'large' || target.heart_count > 0) && <span>{target.heart_count}</span>}
    </button>
  );
}
