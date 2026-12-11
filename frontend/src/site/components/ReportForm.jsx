import { useState } from 'react';
import { api } from '../api';
import { useNotice } from './notice';
import useLoginGate from './useLoginGate';

// "신고" opens a short reason box. Five reports hide the target until a moderator looks.
export default function ReportForm({ kind, id }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [sent, setSent] = useState(false);
  const gate = useLoginGate();
  const notice = useNotice();

  if (sent) return <p className="quiet-note">신고를 접수했어요.</p>;
  if (!open) {
    return (
      <button type="button" className="btn-text" onClick={() => gate('신고하려면') && setOpen(true)}>
        신고
      </button>
    );
  }
  const send = async (e) => {
    e.preventDefault();
    try {
      await api('POST', `/api/v1/${kind}/${id}/report`, { reason });
      setSent(true);
    } catch (err) {
      notice(err.message, 'error');
    }
  };
  return (
    <form className="report-form" onSubmit={send}>
      <label htmlFor="report-reason">신고 사유 (선택)</label>
      <textarea id="report-reason" maxLength={200} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="row">
        <button type="button" className="btn btn-quiet" onClick={() => setOpen(false)}>취소</button>
        <button type="submit" className="btn btn-danger">신고하기</button>
      </div>
    </form>
  );
}
