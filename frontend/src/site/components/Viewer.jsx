import { Component, lazy, Suspense } from 'react';

const Skin3DViewer = lazy(() => import('../../components/Skin3DViewer'));

// A texture that fails to load throws inside the 3D tree; keep the page and say so.
class ViewerBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (this.state.failed) return <div className="stage-loading">3D 캐릭터를 불러오지 못했어요. 새로고침해 보세요.</div>;
    return this.props.children;
  }
}

// One 3D character per page (WebGL contexts are scarce).
export default function Viewer({ skinUrl, model, dye, label }) {
  return (
    <div className="stage" style={{ '--dye': dye }} role="img" aria-label={label}>
      <ViewerBoundary key={skinUrl}>
        <Suspense fallback={<div className="stage-loading">3D 불러오는 중...</div>}>
          <Skin3DViewer skinUrl={skinUrl} model={model} className="stage-canvas" />
        </Suspense>
      </ViewerBoundary>
      <p className="stage-hint">끌어서 돌려 보세요</p>
    </div>
  );
}
