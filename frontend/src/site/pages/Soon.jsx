import { Link } from 'react-router-dom';

// Pages of later stages (editor, dress-up) say so instead of 404ing.
export default function Soon({ title, body }) {
  return (
    <div className="empty page-empty">
      <h1>{title}</h1>
      <p>{body}</p>
      <Link className="btn btn-primary" to="/">갤러리로 가기</Link>
    </div>
  );
}
