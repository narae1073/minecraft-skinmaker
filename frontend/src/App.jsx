import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import CategoryPanel from './components/CategoryPanel';
import StepsPanel from './components/StepsPanel';
import CameraCapture from './components/CameraCapture';
import SelectedPhoto from './components/SelectedPhoto';
import BodyTypePicker from './components/BodyTypePicker';
import CropModal from './components/CropModal';
import useDialog from './useDialog';
import { loadSkinHistory, saveSkinHistory } from './skinHistory';
import { historyMeta } from './historyView';
import LangToggle from './components/LangToggle';
import './App.css';

// three.js 는 첫 화면에 필요 없으므로 결과 카드/편집기가 열릴 때 받는다.
const Skin3DViewer = lazy(() => import('./components/Skin3DViewer'));
const SkinEditor = lazy(() => import('./components/SkinEditor'));

const MAX_UPLOAD_EDGE = 1600;

const shrinkImage = (file) => new Promise((resolve) => {
  if (!file.type.startsWith('image/')) { resolve(file); return; }
  const url = URL.createObjectURL(file);
  const img = new Image();
  img.onload = () => {
    const scale = Math.min(1, MAX_UPLOAD_EDGE / Math.max(img.width, img.height));
    if (scale >= 1) { URL.revokeObjectURL(url); resolve(file); return; }
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(img.width * scale);
    canvas.height = Math.round(img.height * scale);
    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      URL.revokeObjectURL(url);
      resolve(blob ? new File([blob], 'upload.jpg', { type: 'image/jpeg' }) : file);
    }, 'image/jpeg', 0.87);
  };
  img.onerror = () => { URL.revokeObjectURL(url); resolve(file); };
  img.src = url;
});

function App() {
  const mobileSiteUrl = import.meta.env.DEV
    || ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
    ? 'https://skin.achijaser.date'
    : window.location.origin;
  const cameraInputRef = useRef(null);
  const fileInputRef = useRef(null);
  const resultRef = useRef(null);
  const [cameraOpen, setCameraOpen] = useState(false);

  const openCamera = () => {
    const isMobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent)
      || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    if (isMobile) {
      cameraInputRef.current?.click();
    } else {
      setCameraOpen(true);
    }
  };
  const [file, setFile] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [fileError, setFileError] = useState(false);
  const [serverError, setServerError] = useState('');
  const [historyNotice, setHistoryNotice] = useState(''); // 사이드바 인라인 안내
  const [skins, setSkins] = useState([]); // 현재 결과: {url, flatUrl} 쌍 배열
  const [captureError, setCaptureError] = useState('');
  const previewRefs = useRef([]);
  // lazy 3D 뷰어가 실제로 마운트된 카드 — 그 전에는 캡처 버튼을 잠근다.
  const [readyViewers, setReadyViewers] = useState({});
  // 편집: 이 브라우저가 만든 스킨이면 마스크 편집기(새 탭), 아니면 기존 미리보기 모달.
  const openSkinEditor = (skin, index = 1) => {
    if (skin.jobId) {
      window.open(`/edit/${encodeURIComponent(skin.jobId)}?index=${index}`, "_blank", "noopener");
    } else {
      setEditorItem(skin);
    }
  };
  // '스킨 에디터' (owner request, 2026-12-04): open this browser's newest skin
  // that the server can still edit; without one, a fresh copy of the default
  // model skin (POST /api/v1/jobs/demo - no conversion runs).
  const [editorOpening, setEditorOpening] = useState(false);
  const [editorEntryError, setEditorEntryError] = useState('');
  const openEditorEntry = async () => {
    setEditorEntryError('');
    setEditorOpening(true);
    // Opened now, inside the click: a window opened after an await is blocked.
    const win = window.open('', '_blank');
    try {
      let target = null;
      const mine = skinHistory
        .filter((s) => s.jobId)
        .sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0))[0];
      if (mine) {
        const r = await fetch(`/api/v1/jobs/${encodeURIComponent(mine.jobId)}`, { credentials: 'same-origin' });
        if (r.ok) {
          const m = /_c(\d+)\.png/.exec(mine.url || '');
          target = { id: mine.jobId, index: m ? Number(m[1]) : 1 };
        }
      }
      if (!target) {
        const r = await fetch('/api/v1/jobs/demo', { method: 'POST', credentials: 'same-origin' });
        const j = await r.json().catch(() => ({}));
        if (!r.ok || !j.job?.id) throw new Error(j.detail?.message || String(r.status));
        target = { id: j.job.id, index: 1 };
      }
      const url = `/edit/${encodeURIComponent(target.id)}?index=${target.index}`;
      if (win) {
        win.opener = null;
        win.location.href = url;
      } else {
        window.location.href = url;
      }
    } catch (e) {
      win?.close();
      setEditorEntryError(`스킨 에디터를 열지 못했어요${e?.message ? ` (${e.message})` : ''}. 잠시 후 다시 시도해주세요.`);
    } finally {
      setEditorOpening(false);
    }
  };
  const downloadPreview = async (index) => {
    setCaptureError('');
    const blob = await previewRefs.current[index]?.capture?.();
    if (!blob) {
      setCaptureError('미리보기 캡처를 만들지 못했어요. 잠시 후 다시 시도해주세요.');
      return;
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `skin_preview_${index + 1}.png`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const [editorItem, setEditorItem] = useState(null); // SkinEditor 모달 대상 ({url, flatUrl, steps, model})
  const [noiseLevel, setNoiseLevel] = useState(50); // 노이즈 세기 % (기본 50 — 사용자 결정 2026-10-13)
  const [skinModel, setSkinModel] = useState('classic'); // 체형: classic(4px 팔) | slim(3px 팔)
  const [showSteps, setShowSteps] = useState(false); // 처리 과정 표시 (기본 해제 — 사용자 결정)
  const [hairColorOn, setHairColorOn] = useState(false); // 수동 hair colour override (source-limited notes)
  const [hairColor, setHairColor] = useState('#d4af37');
  const [catInfo, setCatInfo] = useState(null); // 분류 카테고리 {attributes, candidates, noiseLevel} (설계 §11)
  const [steps, setSteps] = useState(null); // 처리 과정 시트 {clean, full} (설계 §12)
  const abortRef = useRef(null);
  const serverErrorRef = useRef(null);
  useDialog(serverErrorRef, Boolean(serverError), () => setServerError(''));
  const [cropOpen, setCropOpen] = useState(false);
  const [loadingPct, setLoadingPct] = useState(0);
  const [loadingStage, setLoadingStage] = useState('');
  const [cropSize, setCropSize] = useState(null); // no_face 응답의 image_size

  useEffect(() => {
    const abort = () => abortRef.current?.abort();
    window.addEventListener('beforeunload', abort);
    return () => {
      window.removeEventListener('beforeunload', abort);
      abortRef.current?.abort();
    };
  }, []);

  // 결과 섹션은 설정 아래에 있다. 모바일에서 변환 후 결과가 화면 밖이면
  // (미리보기 모달 제거 이후) 결과가 보이도록 스크롤한다.
  useEffect(() => {
    if (!skins.length) return;
    const el = resultRef.current;
    if (!el || el.getBoundingClientRect().top < window.innerHeight) return;
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }, [skins]);

  // 사이드바 및 스킨 기록 관련 상태
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [skinHistory, setSkinHistory] = useState(loadSkinHistory); // 누적 스킨 보관 (localStorage)
  const [selectedSkins, setSelectedSkins] = useState([]); // 삭제를 위해 선택된 스킨의 인덱스 배열
  const [confirmClearHistory, setConfirmClearHistory] = useState(false); // 전체 삭제 2단계 확인

  useEffect(() => {
    saveSkinHistory(skinHistory);
  }, [skinHistory]);

  const handleFileChange = (e) => {
    const selectedFile = e.target.files[0];
    
    if (selectedFile) {
      if (!selectedFile.type.startsWith('image/')) {
        setFileError(true);
        setFile(null);
        e.target.value = '';

        setTimeout(() => {
          setFileError(false);
        }, 2500);
        return;
      }
      shrinkImage(selectedFile).then(setFile);
    }
  };

  const handleGenerate = async (cropBox = null) => {
    if (!file) return; // 버튼이 사진 없을 때 비활성 상태이므로 방어용

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoadingPct(0);
    setLoadingStage('사진을 올리는 중이에요');
    setIsLoading(true);
    setSkins([]);
    setServerError('');
    setCaptureError('');
    setCatInfo(null);
    setSteps(null);

    const showFailure = (detail) => {
      setServerError(detail.message || '스킨 생성에 실패했어요.');
      if (detail.can_crop && detail.image_size) {
        setCropSize(detail.image_size);
        setCropOpen(true);
      }
    };

    try {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('noise_level', String(noiseLevel / 100));
      formData.append('steps', showSteps ? '1' : '0');
      formData.append('skin_model', skinModel);
      if (hairColorOn) formData.append('hair_color', hairColor);
      if (cropBox) formData.append('crop', JSON.stringify(cropBox));

      const response = await fetch('/api/v1/generate-skin', {
        method: 'POST',
        body: formData,
        signal: controller.signal,
        headers: { Accept: 'text/event-stream' },
      });

      const contentType = response.headers.get('content-type') || '';
      let data = null;
      if (contentType.includes('text/event-stream')) {
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let streamError = null;
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          let split;
          while ((split = buffer.indexOf('\n\n')) >= 0) {
            const chunk = buffer.slice(0, split);
            buffer = buffer.slice(split + 2);
            const event = (chunk.match(/^event: (.+)$/m) || [])[1];
            const raw = (chunk.match(/^data: (.+)$/m) || [])[1];
            if (!raw) continue;
            let obj;
            try { obj = JSON.parse(raw); } catch { continue; }
            if (event === 'progress') {
              setLoadingPct(obj.pct ?? 0);
              setLoadingStage(obj.label || '');
            } else if (event === 'result') {
              data = obj;
            } else if (event === 'error') {
              // 서버 HTTPException.detail 이 그대로 온다 — 문자열이거나 {message, can_crop, image_size} 객체
              streamError = typeof obj.message === 'string' ? { message: obj.message } : (obj.message || {});
            }
          }
        }
        if (streamError) { showFailure(streamError); return; }
        if (!data) { setServerError('응답이 비어 있어요. 다시 시도해주세요.'); return; }
      } else {
        data = await response.json().catch(() => null);
      }
      if (!response.ok) {
        const detail = data?.detail || {};
        showFailure({ ...detail, message: detail.message || data?.message || `서버 오류 (${response.status})` });
        return;
      }
      if (data.status === 'success') {
        // 스킨을 {url, flatUrl} 쌍으로 보관 — Edit Skin 토글이 두 변형을 스왑한다 (설계 §5)
        const resultModel = data.data.skin_model || 'classic';
        const pairs = (data.data.skins || []).map((url, i) => ({
          url,
          flatUrl: (data.data.skins_flat || [])[i] || null,
          varied: (data.data.candidates || [])[i]?.varied || "",
          steps: data.data.steps || null, // 이 생성의 처리 과정 시트 — 사이드바 편집이 자기 세대의 시트를 연다 (후속 검토 1)
          model: resultModel, // 3D 뷰어 체형 (classic | slim)
          jobId: data.data.job?.editable ? data.data.job.id : null, // 만든 브라우저만 편집 가능 (쿠키)
          createdAt: Date.now(), // localStorage 보관·14일 자동 정리 기준
        }));
        setSkins(pairs);
        setCatInfo({
          attributes: data.data.attributes || null,
          candidates: data.data.candidates || [],
          noiseLevel: data.data.noise_level,
        });
        setSteps(data.data.steps || null);
        // 스킨 생성이 완료되면 기존 기록(skinHistory) 뒤에 새 스킨들을 추가
        setSkinHistory(prev => [...prev, ...pairs]);
      } else {
        setServerError(data?.message || '스킨 생성 실패');
      }
    } catch (error) {
      if (error?.name === 'AbortError') return;
      console.error(error);
      setServerError('서버에 연결하지 못했어요. 백엔드가 켜져 있는지 확인해주세요.');
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setIsLoading(false);
    }
  };

  // 체크박스 선택 토글 기능
  const handleToggleSelect = (index) => {
    if (selectedSkins.includes(index)) {
      setSelectedSkins(prev => prev.filter(i => i !== index));
    } else {
      setSelectedSkins(prev => [...prev, index]);
    }
  };

  // 선택된 스킨 삭제 기능
  const handleDeleteSelected = () => {
    if (selectedSkins.length === 0) {
      setHistoryNotice('삭제할 스킨을 먼저 선택해주세요.');
      setTimeout(() => setHistoryNotice(''), 3000);
      return;
    }
    // 선택되지 않은 인덱스의 스킨들만 남김
    setSkinHistory(prev => prev.filter((_, idx) => !selectedSkins.includes(idx)));
    setSelectedSkins([]); // 선택 상태 초기화
    setConfirmClearHistory(false);
  };

  // 전체 삭제 (2단계 확인 후)
  const handleClearHistory = () => {
    setSkinHistory([]);
    setSelectedSkins([]);
    setConfirmClearHistory(false);
    setHistoryNotice('스킨 기록을 모두 지웠어요.');
    setTimeout(() => setHistoryNotice(''), 3000);
  };

  return (
    <>
      <a className="skip-link" href="#main-content">본문으로 건너뛰기</a>
      {/* 화면 왼쪽 상단: 목록 열기 버튼 */}
      <button className="sidebar-toggle-btn" aria-label={`스킨 목록 열기, 저장된 스킨 ${skinHistory.length}개`} onClick={() => setIsSidebarOpen(true)}>
        ☰ 스킨 목록{skinHistory.length > 0 && <span className="toggle-count">{skinHistory.length}</span>}
      </button>

      {/* 왼쪽 사이드바 (목록 창) */}
      <aside className={`sidebar ${isSidebarOpen ? 'open' : ''}`} aria-label="저장된 스킨 목록">
        <div className="sidebar-header">
          <h2>생성된 스킨 목록{skinHistory.length > 0 && ` (${skinHistory.length})`}</h2>
          <button className="close-btn" aria-label="목록 닫기" onClick={() => setIsSidebarOpen(false)}>✕</button>
        </div>
        
        <div className="sidebar-actions">
          <div className="sidebar-action-row">
            <button className="delete-btn" onClick={handleDeleteSelected} disabled={skinHistory.length === 0}>
              선택 파일 지우기
            </button>
            <button
              className="clear-all-btn"
              onClick={() => setConfirmClearHistory(true)}
              disabled={skinHistory.length === 0}
              aria-expanded={confirmClearHistory}
            >
              전체 삭제
            </button>
          </div>
          {confirmClearHistory && (
            <div className="confirm-clear" role="alertdialog" aria-label="스킨 기록 전체 삭제 확인">
              <p>{`저장된 스킨 ${skinHistory.length}개를 모두 지울까요?`}</p>
              <div className="confirm-clear-actions">
                <button className="delete-btn" onClick={handleClearHistory}>삭제</button>
                <button onClick={() => setConfirmClearHistory(false)}>취소</button>
              </div>
            </div>
          )}
          {historyNotice && <p role="status" className="inline-notice">{historyNotice}</p>}
        </div>

        <div className="sidebar-content">
          {skinHistory.length === 0 ? (
            <p className="empty-msg">아직 생성된 스킨이 없습니다.</p>
          ) : (
            <ul className="skin-list">
              {skinHistory.map((skin, index) => {
                const meta = historyMeta(skin.createdAt);
                return (
                  <li key={index} className={`skin-list-item${meta.expiring ? ' expiring' : ''}`}>
                    <input
                      type="checkbox"
                      className="skin-checkbox"
                      checked={selectedSkins.includes(index)}
                      onChange={() => handleToggleSelect(index)}
                      aria-label={`스킨 ${index + 1} 선택`}
                    />
                    {/* 스킨 썸네일 (64x64 이미지를 픽셀 깨짐 없이 보여줌) */}
                    <img src={skin.url} alt={`스킨 ${index + 1}`} className="skin-thumbnail" />
                    <div className="skin-item-main">
                      <a href={skin.url} download={`skin_${index + 1}.png`} className="sidebar-download-link">
                        스킨 {index + 1}
                      </a>
                      <span className="skin-item-meta">
                        <span>{meta.created}</span>
                        <span className={meta.expiring ? 'skin-expiry expiring' : 'skin-expiry'}>{meta.expiry}</span>
                      </span>
                    </div>
                    <button className="edit-btn" onClick={() => { openSkinEditor(skin); setIsSidebarOpen(false); }}>
                      편집
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </aside>

      {/* 에러 및 로딩 오버레이 */}
      {serverError && (
        <div ref={serverErrorRef} tabIndex={-1} role="alertdialog" aria-modal="true" aria-labelledby="server-error-title" className="loading-overlay">
          <h2 id="server-error-title">스킨 생성 실패</h2>
          <p>{serverError}</p>
          <div className="error-actions">
            <button type="button" className="file-picker-btn" onClick={() => setServerError('')}>닫기</button>
            {file && (
              <button type="button" className="generate-btn" onClick={() => handleGenerate()}>다시 시도</button>
            )}
          </div>
        </div>
      )}

      {isLoading && (
        <div className="loading-overlay" role="status" aria-live="polite">
          <div className="loading-card">
            <h2>스킨을 만들고 있어요</h2>
            <div
              className="loading-bar"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(loadingPct)}
            >
              <div className="loading-bar-fill" style={{ width: `${loadingPct}%` }} />
            </div>
            <p className="loading-stage">{loadingStage || '준비 중이에요'}</p>
            <p className="loading-hint">보통 10초 정도 걸려요. 창을 닫지 말아 주세요.</p>
          </div>
        </div>
      )}

      {/* 메인 화면 컨테이너 */}
      <main className="container" id="main-content" tabIndex={-1}>
        <p className="sr-only" role="status">
          {skins.length > 0 ? `스킨 후보 ${skins.length}개가 생성되었습니다.` : ''}
        </p>
        <div className="site-header">
          <h1>마인크래프트 스킨 메이커</h1>
          <LangToggle />
          <a className="mobile-site-qr" href={mobileSiteUrl} aria-label="모바일로 사이트 열기">
            <QRCodeSVG value={mobileSiteUrl} size={104} marginSize={4} level="M" title="모바일 접속 QR코드" />
            <span>모바일로 열기</span>
          </a>
        </div>
        
        <div className="upload-section">
          <input
            ref={cameraInputRef}
            type="file"
            accept="image/*"
            capture="environment"
            hidden
            onChange={handleFileChange}
            onClick={(e) => { e.currentTarget.value = ''; }}
          />
          <div className="upload-panel camera-panel">
            <p className="camera-hint">PC 웹캠 또는 모바일 카메라로 촬영할 수 있어요.</p>
            <button
              type="button"
              onClick={openCamera}
              disabled={isLoading}
              className="generate-btn camera-btn"
            >
              카메라로 사진 찍어 업로드
            </button>
          </div>
          <div className="upload-panel">
            <input ref={fileInputRef} type="file" accept="image/jpeg, image/png" onChange={handleFileChange} hidden />
            <div className="file-picker">
              <button type="button" className="file-picker-btn" onClick={() => fileInputRef.current?.click()} disabled={isLoading}>파일 선택</button>
              <span className="file-picker-name" title={file?.name}>{file?.name || '선택된 파일 없음'}</span>
            </div>
          </div>
          <details className="config-section">
            <summary className="config-summary">설정</summary>
            <div className="config-row">
              <label htmlFor="noise-level">노이즈 강도</label>
              <input
                id="noise-level"
                aria-describedby="noise-help"
                type="range"
                min="0"
                max="100"
                step="5"
                value={noiseLevel}
                onChange={(e) => setNoiseLevel(Number(e.target.value))}
              />
              <span className="noise-readout">{noiseLevel}%</span>
            </div>
            <p id="noise-help" className="config-help">픽셀마다 밝기를 조금씩 달리해 옷감과 머리카락의 질감을 살려요. 높을수록 얼룩덜룩해지고, 0%면 노이즈 없이 매끈한 단색으로 칠해요.</p>
            <div className="config-row">
              <label htmlFor="hair-color-on">
                <input
                  id="hair-color-on"
                  type="checkbox"
                  checked={hairColorOn}
                  onChange={(e) => setHairColorOn(e.target.checked)}
                />
                머리색 직접 지정
              </label>
              {hairColorOn && (
                <input
                  id="hair-color"
                  type="color"
                  value={hairColor}
                  onChange={(e) => setHairColor(e.target.value)}
                  aria-label="머리색"
                />
              )}
            </div>
            <p className="config-help">사진에서 금발을 못 읽는 경우(머리가 가려짐) 직접 지정해요.</p>
            <div className="config-row">
              <label htmlFor="show-steps">
                <input
                  id="show-steps"
                  type="checkbox"
                  checked={showSteps}
                  onChange={(e) => setShowSteps(e.target.checked)}
                />
                처리 과정 표시 <small>(끄면 단계 이미지를 만들지 않아요)</small>
              </label>
            </div>
          </details>

          {fileError && <p role="alert" className="inline-notice">이미지 파일(JPEG/PNG)만 첨부할 수 있어요.</p>}
          {file && (
            <SelectedPhoto
              file={file}
              disabled={isLoading}
              onReplace={() => fileInputRef.current?.click()}
              onRemove={() => {
                setFile(null);
                if (fileInputRef.current) fileInputRef.current.value = '';
              }}
            />
          )}
          <BodyTypePicker value={skinModel} onChange={setSkinModel} disabled={isLoading} />
          <div className="convert-group">
            <button
              onClick={() => handleGenerate()}
              disabled={isLoading || !file}
              aria-describedby={file ? undefined : 'convert-hint'}
              className="generate-btn"
            >
              {isLoading ? '생성 중...' : '스킨 변환하기'}
            </button>
            {!file && !isLoading && <p id="convert-hint" className="upload-hint">먼저 사진을 선택해 주세요.</p>}
            <button
              type="button"
              onClick={openEditorEntry}
              disabled={editorOpening}
              className="generate-btn editor-entry-btn"
              title="변환한 스킨이 있으면 그 스킨을, 없으면 기본 모델 스킨을 스킨 에디터에서 열어요"
            >
              {editorOpening ? '여는 중...' : '스킨 에디터'}
            </button>
            {editorEntryError && <p role="alert" className="inline-notice">{editorEntryError}</p>}
          </div>
        </div>

        {cameraOpen && (
          <CameraCapture
            onCapture={(photo) => { setFile(photo); setCameraOpen(false); }}
            onClose={() => setCameraOpen(false)}
            onChooseFile={() => { cameraInputRef.current?.click(); setCameraOpen(false); }}
          />
        )}



        {skins.length > 0 && (
          <div className="result-section" ref={resultRef}>
            <p className="result-note">이 스킨들은 왼쪽 위 <strong>☰ 스킨 목록</strong>에도 저장돼요. 목록에서 다운로드하거나 삭제할 수 있어요.</p>
            {captureError && <p role="alert" className="inline-notice">{captureError}</p>}
            <div className="compare-grid">
              {skins.map((skin, index) => (
                <div key={index} className="skin-card candidate-card">
                  <h2>후보 {index + 1}</h2>
                  {skin.varied && skin.varied !== "as-answered" && (
                    <p className="varied-note">{skin.varied}</p>
                  )}
                  <Suspense fallback={<div className="candidate-viewer viewer-skeleton" aria-hidden="true"><span>3D 불러오는 중…</span></div>}>
                    <Skin3DViewer
                      ref={(el) => {
                        previewRefs.current[index] = el;
                        if (el) setReadyViewers((prev) => (prev[index] ? prev : { ...prev, [index]: true }));
                      }}
                      skinUrl={skin.url}
                      model={skin.model}
                      className="candidate-viewer"
                    />
                  </Suspense>
                  <div className="card-actions">
                    <button className="edit-btn" onClick={() => openSkinEditor(skin, index + 1)}>
                      스킨 편집
                    </button>
                    <a href={skin.url} download={`skin_option_${index + 1}.png`} className="download-btn">
                      스킨 다운로드
                    </a>
                    <button
                      type="button"
                      className="capture-btn"
                      onClick={() => downloadPreview(index)}
                      disabled={!readyViewers[index]}
                      title="현재 3D 미리보기를 투명 PNG로 저장"
                      aria-label={`후보 ${index + 1} 미리보기 캡처 다운로드`}
                    >
                      캡처
                    </button>
                  </div>
                </div>
              ))}
            </div>
            <div className="official-skin-row">
              <a
                className="official-skin-btn"
                href="https://www.minecraft.net/en-us/profile/skin"
                target="_blank"
                rel="noopener noreferrer"
                aria-label="마인크래프트 공식 스킨 관리 페이지 열기 (새 탭)"
              >
                공식 스킨 관리 페이지 열기
                <svg
                  className="official-skin-external"
                  viewBox="0 0 16 16"
                  aria-hidden="true"
                  focusable="false"
                  shapeRendering="crispEdges"
                >
                  <g
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="square"
                    strokeLinejoin="miter"
                  >
                    <path d="M6 3H3v10h10v-3" />
                    <path d="M9 2h5v5" />
                    <path d="M14 2 7 9" />
                  </g>
                </svg>
              </a>
              <p className="official-skin-hint">다운로드한 PNG를 자바 에디션 공식 페이지에서 업로드하세요.</p>
            </div>
            {/* 순서 (사용자 지시): 원본+후보 행 → 분류 결과+처리 과정 행 */}
            <div className={`analysis-row ${steps?.clean ? "" : "analysis-single"}`}>
              <CategoryPanel attributes={catInfo?.attributes} noiseLevel={catInfo?.noiseLevel} />
              <StepsPanel steps={steps} />
            </div>
          </div>
        )}

        {editorItem && (
          <Suspense fallback={null}>
            <SkinEditor skin={editorItem} steps={editorItem.steps} onClose={() => setEditorItem(null)} />
          </Suspense>
        )}

        {cropOpen && cropSize && file && (
          <CropModal
            file={file}
            imageSize={cropSize}
            onApply={(box) => { setCropOpen(false); handleGenerate(box); }}
            onClose={() => setCropOpen(false)}
          />
        )}

        <footer className="footer">
          &copy; 2026 몬태규. All rights reserved.
          <br />
          <small>공개 데모입니다. 민감한 사진은 올리지 마세요. 업로드한 사진은 서버에 저장되지 않습니다.</small>
        </footer>
      </main>
    </>
  );
}

export default App;
