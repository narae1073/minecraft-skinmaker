// The editor's working area, the same for outfits and photo skins (the layout
// of the old mask editor): the flat skin on the left, the tool rail, the 3D view,
// and a side panel on the right. Narrower screens show one of the two views at
// a time; phones get the tools in a bottom bar instead of the rail.
import { useState } from 'react';
import AtlasPane from './AtlasCanvas';
import { Quickbar, ToolRail } from './EditorUI';
import PaintViewer from './PaintViewer';

const VIEWS = [['front', '앞'], ['back', '뒤'], ['left', '왼쪽'], ['right', '오른쪽']];

export default function Workspace({ paint, image, model, layer, hidden, label, overlay, children }) {
  const [view, setView] = useState(null);
  const [pane, setPane] = useState('3d');
  const hand = paint.tool === 'hand';
  return (
    <div className="workspace">
      <div className="pane-switch" role="group" aria-label="보기">
        <button type="button" aria-pressed={pane === '3d'} onClick={() => setPane('3d')}>3D</button>
        <button type="button" aria-pressed={pane === '2d'} onClick={() => setPane('2d')}>펼친 그림</button>
      </div>
      <section className={`pane pane-2d${pane === '2d' ? ' is-open' : ''}`} aria-label="펼친 그림">
        <AtlasPane image={image} model={model} paint={paint} label={label}
          hint="휠로 확대, 손 도구나 가운데 버튼으로 옮겨요. 오른쪽 버튼으로 색을 집어요." />
      </section>
      <ToolRail paint={paint} />
      <section className={`pane pane-3d${pane === '3d' ? ' is-open' : ''}`} aria-label="3D">
        <PaintViewer image={image} model={model} layer={layer} hidden={hidden} view={view} cursor={paint.cursor}
          paintable={!hand} onStrokeStart={paint.onStrokeStart} onStroke={paint.onStroke} onStrokeEnd={paint.onStrokeEnd}
          label={label}>
          {overlay}
        </PaintViewer>
        <div className="view-buttons" role="group" aria-label="방향">
          {VIEWS.map(([v, l]) => (
            <button key={v} type="button" onClick={() => setView({ name: v, at: Date.now() })}>{l}</button>
          ))}
        </div>
        <p className="pane-hint">
          {hand ? '손 도구: 끌어서 돌리고, 휠로 확대해요.' : '왼쪽 버튼(한 손가락)으로 칠하고, 오른쪽 버튼(두 손가락)으로 돌려요.'}
        </p>
      </section>
      <aside className="side" aria-label="설정">{children}</aside>
      <Quickbar paint={paint} />
    </div>
  );
}
