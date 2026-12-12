// /edit/{id}: a skin made from a photo, in the same editor as the outfits. The
// skin the server renders from the photo is the background; the drawing is a
// layer on top of it (the job's overlay grid), saved to this skin only. Styles
// are picked from picture cards instead of the old editor's attribute panel.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { convert } from '../../community/compose';
import { jobApi, saveBlob } from '../api';
import { useNotice } from '../components/notice';
import { ColorPanel, ViewPanel } from '../editor/EditorUI';
import { fromDataURL } from '../editor/images';
import StylePanel from '../editor/StylePanel';
import usePaint from '../editor/usePaint';
import { gridToImage, imageToGrid, skinScene } from '../editor/skinScene';
import Workspace from '../editor/Workspace';
import useTitle from '../components/useTitle';

const ERRORS = {
  403: '이 스킨은 만든 브라우저에서만 편집할 수 있어요.',
  404: '그 스킨을 찾을 수 없어요. 보관 기간이 지났을 수 있어요.',
};

export default function SkinEditPage() {
  const { token } = useParams();
  const [params] = useSearchParams();
  const index = Number(params.get('index')) || 1;
  const notice = useNotice();
  useTitle('사진으로 만든 스킨');

  const [job, setJob] = useState(null);       // {model, attributes, enums, photo, hat_color, candidates}
  const [base, setBase] = useState(null);     // the photo skin, without the drawing
  const [failure, setFailure] = useState(null);
  const [layer, setLayer] = useState('L1');
  const [others, setOthers] = useState('show');
  const [hidden, setHidden] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedVersion, setSavedVersion] = useState(0);
  const [epoch, setEpoch] = useState(0);

  const model = job?.model || 'classic';
  const sceneRef = useRef(null);
  const readFull = useCallback(() => sceneRef.current?.full, []);
  const saveRef = useRef(null);
  const paint = usePaint({ model, readFull, onSave: () => saveRef.current?.() });
  const { drawing, snap, load, version } = paint;
  const dirty = version !== savedVersion;

  const fetchSkin = useCallback(async (bodyModel) => {
    const q = new URLSearchParams({ index: String(index) });
    if (bodyModel) q.set('model', bodyModel);
    const data = await jobApi('GET', `/api/v1/jobs/${token}/drawing?${q}`);
    const image = await fromDataURL(data.base);
    return { data, image };
  }, [token, index]);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const { data, image } = await fetchSkin(null);
        if (!live) return;
        setJob(data);
        setBase(image);
        load(gridToImage(data.grid));
        // load() bumps the version once; that state is the saved one.
        setSavedVersion((v) => v + 1);
      } catch (e) {
        if (live) setFailure(e);
      }
    })();
    return () => { live = false; };
  }, [fetchSkin, load]);

  // Leaving with unsaved strokes asks first.
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const scene = useMemo(() => (base ? skinScene(base, snap, others) : null), [base, snap, others]);
  useEffect(() => { sceneRef.current = scene; }, [scene]);

  // A style pick or a reset: the server re-renders the photo skin; the drawing stays.
  const changeStyle = async (body) => {
    setBusy(true);
    try {
      const res = await jobApi('POST', `/api/v1/jobs/${token}/attributes`, { index, ...body });
      const { data, image } = await fetchSkin(model);
      setJob((j) => ({ ...j, attributes: data.attributes, hat_color: res.hat_color }));
      setBase(image);
      setEpoch((n) => n + 1);
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setBusy(false);
    }
  };
  const applyStyle = (changes, hatColor) => changeStyle({ attributes: changes, ...(hatColor ? { hat_color: hatColor } : {}) });
  const resetStyles = () => {
    if (!window.confirm('옷과 머리를 사진에서 읽은 대로 되돌릴까요? 직접 그린 그림은 그대로 남아요.')) return;
    changeStyle({ reset: true });
  };

  const switchModel = async (next) => {
    if (next === model || busy) return;
    setBusy(true);
    try {
      const { data, image } = await fetchSkin(next);
      load(convert(drawing.current, model, next), { keepHistory: false, edited: true });
      setJob((j) => ({ ...j, model: data.model, attributes: data.attributes }));
      setBase(image);
      setEpoch((n) => n + 1);
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    if (saving) return false;
    setSaving(true);
    try {
      await jobApi('PUT', `/api/v1/jobs/${token}/drawing`, { index, grid: imageToGrid(drawing.current), model });
      setSavedVersion(version);
      notice('저장했어요.');
      return true;
    } catch (e) {
      notice(e.message, 'error');
      return false;
    } finally {
      setSaving(false);
    }
  };
  useEffect(() => { saveRef.current = save; });

  const downloadSkin = async () => {
    if (dirty && !(await save())) return;
    setSaving(true);
    try {
      const out = await jobApi('POST', `/api/v1/jobs/${token}/render`, { index, model });
      const res = await fetch(out.skin, { credentials: 'same-origin' });
      if (!res.ok) throw new Error(`스킨을 받지 못했어요 (${res.status})`);
      saveBlob(await res.blob(), `skinmaker-${token}-${index}.png`);
    } catch (e) {
      notice(e.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const clearDrawing = () => load(new Uint8ClampedArray(drawing.current.length), { keepHistory: true, edited: true });
  const dyeAll = () => {
    if (!paint.dyeEverything()) notice('물들일 그림이 없어요. 먼저 칠해 주세요.', 'error');
  };

  if (failure) {
    return (
      <div className="empty page-empty">
        <h1>스킨을 열 수 없어요</h1>
        <p>{ERRORS[failure.status] || failure.message}</p>
        <a className="btn btn-primary" href="/photo">사진으로 만들기</a>
      </div>
    );
  }
  if (!scene) return <p className="page-loading">스킨을 불러오는 중...</p>;

  return (
    <div className="editor skin-editor" style={{ '--dye': '#8b8b8b' }}>
      <div className="editor-bar">
        <div className="editor-title">
          <h1>사진으로 만든 스킨</h1>
          <p className="quiet-note">
            {(() => {
              const state = saving ? '저장 중...' : dirty ? '저장하지 않은 변경이 있어요' : '저장됨';
              return (job.candidates || []).length > 1 ? `후보 ${index} · ${state}` : state;
            })()}
          </p>
        </div>
        <div className="editor-bar-actions">
          <a className="btn-text" href="/photo">사진 페이지로</a>
          <button type="button" className="btn" onClick={save} disabled={saving || !dirty}>저장</button>
          <button type="button" className="btn btn-primary" onClick={downloadSkin} disabled={saving}>저장하고 PNG 받기</button>
        </div>
      </div>

      <Workspace paint={paint} image={scene.shown} model={model} layer={layer} hidden={hidden} label="사진으로 만든 스킨 편집 화면"
        overlay={busy ? <p className="stage-busy">다시 그리는 중...</p> : null}>
        <ColorPanel paint={paint} onDyeAll={dyeAll} />
        <StylePanel token={token} index={index} model={model} attributes={job.attributes} enums={job.enums}
          hatColor={job.hat_color} color={paint.color} epoch={epoch} busy={busy} apply={applyStyle} />
        <section className="side-section" aria-labelledby="side-body">
          <h2 id="side-body" className="side-title">체형</h2>
          <div className="seg" role="group" aria-label="체형">
            <button type="button" aria-pressed={model === 'classic'} disabled={busy} onClick={() => switchModel('classic')}>보통 팔 (4px)</button>
            <button type="button" aria-pressed={model === 'slim'} disabled={busy} onClick={() => switchModel('slim')}>얇은 팔 (3px)</button>
          </div>
        </section>
        <ViewPanel layer={layer} setLayer={setLayer} others={others} setOthers={setOthers} othersLegend="원래 스킨"
          hidden={hidden} setHidden={setHidden} />
        <div className="side-section start" role="group" aria-label="되돌리기">
          <button type="button" className="btn-text" onClick={resetStyles} disabled={busy}>사진 추정으로 되돌리기</button>
          <button type="button" className="btn-text" onClick={clearDrawing}>그린 것 모두 지우기</button>
        </div>
      </Workspace>
    </div>
  );
}
