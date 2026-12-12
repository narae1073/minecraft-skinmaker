// The pieces both editors are built from: the tool rail beside the 3D view, the
// colour panel, the view options and the phone toolbar.
import { BRUSHED, PALETTE, SIZES, TOOLS } from './usePaint';

// Pixel icons drawn from rows ('#' = filled), so they sit with the skins.
const ICONS = {
  hand: ['....##....', '..#.##.#..', '..#.##.#..', '..######.#', '..######.#', '..#######.', '.########.', '..#######.', '...#####..', '...#####..'],
  pen: ['.......##.', '......####', '.....####.', '....####..', '...####...', '..####....', '.####.....', '.###......', '##........', '#.........'],
  eraser: ['......##..', '.....####.', '....######', '...######.', '..#.####..', '.#...##...', '#...#.....', '.#.#......', '..#.......', '.#########'],
  fill: ['...#......', '..#.#.....', '.#...#....', '#..#..#...', '.#..#..#.#', '..#...#..#', '...#.#..##', '....#...##', '..........', '..........'],
  picker: ['.......##.', '......####', '.....####.', '....#.##..', '...#.#....', '..#.#.....', '.#.#......', '.##.......', '#.........', '..........'],
  darken: ['..######..', '.##.....#.', '###.....##', '####....##', '#####...##', '######..##', '#######.##', '.#######..', '..######..', '..........'],
  lighten: ['....#.....', '.#..#..#..', '..#...#...', '...###....', '##.###.##.', '...###....', '..#...#...', '.#..#..#..', '....#.....', '..........'],
  dye: ['....#.....', '...###....', '...###....', '..#####...', '.##.####..', '.#.#####..', '.#######..', '..#####...', '...###....', '..........'],
  undo: ['..#.......', '.##.......', '#######...', '.##....#..', '..#.....#.', '........#.', '.......#..', '....###...'],
  redo: ['.......#..', '.......##.', '...#######', '..#....##.', '.#.....#..', '.#........', '..#.......', '...###....'],
  mirror: ['....#.....', '.#..#..#..', '##..#..##.', '###.#.###.', '##..#..##.', '.#..#..#..', '....#.....'],
  grain: ['#.#..#.#..', '..#.#..#.#', '#...#.#...', '.#.#...#.#', '#..#.#.#..', '..#..#...#', '#.#.#..#.#'],
};

function pathOf(rows) {
  let d = '';
  rows.forEach((row, y) => {
    for (let x = 0; x < row.length; x++) if (row[x] === '#') d += `M${x} ${y}h1v1h-1z`;
  });
  return d;
}

export function PixelIcon({ name }) {
  const rows = ICONS[name];
  const w = Math.max(...rows.map((r) => r.length));
  return (
    <svg className="picon" viewBox={`0 0 ${w} ${rows.length}`} aria-hidden="true" shapeRendering="crispEdges">
      <path d={pathOf(rows)} fill="currentColor" />
    </svg>
  );
}

function ToolButton({ paint, t }) {
  return (
    <button type="button" className="rail-btn" aria-pressed={paint.tool === t.id} onClick={() => paint.setTool(t.id)}
      title={`${t.label} (${t.key.toUpperCase()})`} aria-label={t.label}>
      <PixelIcon name={t.id} />
    </button>
  );
}

export function UndoButtons({ paint, className = 'rail-btn' }) {
  return (
    <>
      <button type="button" className={className} onClick={paint.undo} disabled={!paint.hist.undo} title="실행 취소 (Ctrl+Z)" aria-label="되돌리기">
        <PixelIcon name="undo" />
      </button>
      <button type="button" className={className} onClick={paint.redo} disabled={!paint.hist.redo} title="다시 실행 (Ctrl+Shift+Z)" aria-label="다시">
        <PixelIcon name="redo" />
      </button>
    </>
  );
}

// The vertical rail beside the 3D view: every tool, the brush, mirror, grain, undo.
export function ToolRail({ paint }) {
  return (
    <div className="rail" role="toolbar" aria-label="도구" aria-orientation="vertical">
      <div className="rail-group" role="group" aria-label="그리기 도구">
        {TOOLS.map((t) => <ToolButton key={t.id} paint={paint} t={t} />)}
      </div>
      <div className="rail-group" role="group" aria-label="붓 크기">
        {SIZES.map((n) => (
          <button key={n} type="button" className="rail-btn rail-size" aria-pressed={paint.size === n} onClick={() => paint.setSize(n)}
            title={`붓 ${n}×${n} ([ ])`} disabled={!BRUSHED.has(paint.tool)}>
            <span className="size-dot" style={{ '--n': n }} aria-hidden="true" />
            <span className="sr-only">{`${n}×${n}`}</span>
          </button>
        ))}
      </div>
      <div className="rail-group" role="group" aria-label="붓 옵션">
        <button type="button" className="rail-btn" aria-pressed={paint.mirror} onClick={() => paint.setMirror((m) => !m)}
          title="좌우 대칭 (M)" aria-label="좌우 대칭">
          <PixelIcon name="mirror" />
        </button>
        <button type="button" className="rail-btn" aria-pressed={paint.grain} onClick={() => paint.setGrain((g) => !g)}
          title="질감 넣기 (N)" aria-label="질감 넣기">
          <PixelIcon name="grain" />
        </button>
      </div>
      <div className="rail-group" role="group" aria-label="실행 취소"><UndoButtons paint={paint} /></div>
      <label className="rail-color" title="색 고르기">
        <input type="color" value={paint.color} onChange={(e) => paint.chooseColor(e.target.value)} aria-label="색 고르기" />
      </label>
    </div>
  );
}

function swatchList(paint) {
  return [...paint.recent, ...PALETTE.filter((c) => !paint.recent.includes(c))];
}

function Swatch({ paint, c }) {
  return (
    <button type="button" className="swatch-btn" style={{ background: c }} aria-label={`색 ${c}`}
      aria-pressed={c === paint.color} onClick={() => paint.chooseColor(c)} />
  );
}

export function ColorPanel({ paint, onDyeAll }) {
  return (
    <section className="side-section palette" aria-labelledby="side-color">
      <h2 id="side-color" className="side-title">색</h2>
      <label className="current-color">
        <input type="color" value={paint.color} onChange={(e) => paint.chooseColor(e.target.value)} />
        <span>{paint.color}</span>
      </label>
      <div className="swatches">{swatchList(paint).map((c) => <Swatch key={c} paint={paint} c={c} />)}</div>
      <button type="button" className="tool dye-all" onClick={onDyeAll}
        title="그림의 명암은 그대로 두고 색만 바꿔요">이 색으로 전체 물들이기</button>
    </section>
  );
}

const PART_TOGGLES = [['head', '머리'], ['body', '몸'], ['arms', '팔'], ['legs', '다리']];

// What the 3D view shows: the layer to paint, what is under the drawing, which body parts.
export function ViewPanel({ layer, setLayer, others, setOthers, othersLegend, hidden, setHidden }) {
  const toggle = (part) => setHidden((h) => {
    const next = new Set(h);
    if (next.has(part)) next.delete(part); else next.add(part);
    return next;
  });
  return (
    <section className="side-section" aria-labelledby="side-view">
      <h2 id="side-view" className="side-title">보기</h2>
      <div className="seg" role="group" aria-label="3D에서 칠할 층">
        <span className="seg-label">칠할 층</span>
        <button type="button" aria-pressed={layer === 'L1'} onClick={() => setLayer('L1')}>안쪽</button>
        <button type="button" aria-pressed={layer === 'L2'} onClick={() => setLayer('L2')} title="겉옷·머리 볼륨">바깥</button>
      </div>
      <div className="seg" role="group" aria-label={othersLegend}>
        <span className="seg-label">{othersLegend}</span>
        {[['show', '보이기'], ['dim', '흐리게'], ['hide', '숨기기']].map(([id, label]) => (
          <button key={id} type="button" aria-pressed={others === id} onClick={() => setOthers(id)}>{label}</button>
        ))}
      </div>
      <div className="seg" role="group" aria-label="3D에서 보일 부위">
        <span className="seg-label">부위</span>
        {PART_TOGGLES.map(([id, label]) => (
          <button key={id} type="button" aria-pressed={!hidden.has(id)} onClick={() => toggle(id)}
            title={hidden.has(id) ? `${label} 보이기` : `${label} 숨기기`}>{label}</button>
        ))}
      </div>
    </section>
  );
}

// Phones: the tools, colours and undo stay at the bottom of the screen while you paint.
export function Quickbar({ paint }) {
  return (
    <div className="quickbar" role="toolbar" aria-label="빠른 도구">
      <div className="quickbar-row">
        {TOOLS.map((t) => <ToolButton key={t.id} paint={paint} t={t} />)}
        <button type="button" className="rail-btn" aria-pressed={paint.mirror} onClick={() => paint.setMirror((m) => !m)}
          title="좌우 대칭 (M)" aria-label="좌우 대칭"><PixelIcon name="mirror" /></button>
      </div>
      <div className="quickbar-colors">
        <input type="color" className="quick-color" value={paint.color} aria-label="색 고르기" onChange={(e) => paint.chooseColor(e.target.value)} />
        <div className="quickbar-row">{swatchList(paint).slice(0, 12).map((c) => <Swatch key={c} paint={paint} c={c} />)}</div>
        <UndoButtons paint={paint} />
      </div>
    </div>
  );
}
