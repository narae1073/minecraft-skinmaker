import { api } from '../api';
import { useAuth } from '../auth';
import { useNotice } from './notice';

// On someone else's item or look, an admin can hide it (or show it again)
// without waiting for reports.
export default function ModerateButton({ kind, target, onChange }) {
  const { user } = useAuth();
  const notice = useNotice();
  if (!user?.admin || target.mine) return null;
  const toggle = async () => {
    try {
      const data = await api('POST', `/api/v1/admin/${kind}/${target.id}/hidden`, { hidden: !target.hidden });
      onChange({ ...target, hidden: data.hidden });
      notice(data.hidden ? '숨겼어요.' : '다시 보이게 했어요. 신고 기록도 지웠어요.');
    } catch (e) {
      notice(e.message, 'error');
    }
  };
  return (
    <button type="button" className="btn btn-quiet" onClick={toggle}>
      {target.hidden ? '관리: 다시 보이게' : '관리: 숨기기'}
    </button>
  );
}
