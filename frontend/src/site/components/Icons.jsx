// Small pixel-grid icons (drawn on an 8x8 grid so they sit with the skins).
export function HeartIcon({ filled = false }) {
  return (
    <svg className="icon" viewBox="0 0 8 8" aria-hidden="true" shapeRendering="crispEdges">
      <path
        d="M1 1h2v1h2V1h2v1h1v3H7v1H6v1H5v1H3V7H2V6H1V5H0V2h1z"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth={filled ? 0 : 0.9}
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

export function DownloadIcon() {
  return (
    <svg className="icon" viewBox="0 0 8 8" aria-hidden="true" shapeRendering="crispEdges">
      <path d="M3 0h2v3h2v1H6v1H5v1H3V5H2V4H1V3h2zM0 7h8v1H0z" fill="currentColor" />
    </svg>
  );
}
