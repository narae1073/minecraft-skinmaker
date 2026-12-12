import { Link } from 'react-router-dom';
import useTitle from '../components/useTitle';

export function NotFoundBody({ title = '페이지를 찾을 수 없어요' }) {
  useTitle(title);
  return (
    <div className="empty page-empty">
      <h1>{title}</h1>
      <p>지워졌거나 주소가 바뀌었을 수 있어요.</p>
      <Link className="btn btn-primary" to="/">갤러리로 가기</Link>
    </div>
  );
}

export default function NotFound() {
  return <NotFoundBody />;
}
