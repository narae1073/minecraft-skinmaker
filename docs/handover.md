# handover — skinmaker (2026-11-21, master)

## 1. Project in one paragraph

Photo → Minecraft 64×64 skin pipeline.
S0 quality/face detection (YuNet) → S1 colour measurement (white-balance + band/cascade) → SCHP human-parsing mask (colour localization for bottom/hair/shoes — default ON) → S2 classification (double query, uncertainty flags) → S3 parametric render (+ deterministic noise) → S4 candidates (1–3 variants from double-query disagreements) → web app (FastAPI + React 19 / three.js with 3D viewer and an owner-only per-skin mask editor).

## 2. Current state (verified 2026-11-22)

- Tests: **804 passed** (`tests/fixtures/` committed; 155 s on 2026-11-21 with the local SCHP model; ~10 s without it). Tests no longer need the 66 MB SCHP model: the jeans-rule tests stub a zero mask and `test_parsing` uses a dummy model path with a fake session.
- Frontend: `npm run lint` clean, `npm test` → **20 passed** (Vitest 5), `npm run build` green (Vite 8 / Node 24). UI: Minecraft GUI theme — self-hosted NeoDunggeunmo (SIL OFL 1.1), dark dirt tile, gray bevel buttons, green primary, emerald/gold accents. The 3D viewer/editor are lazy chunks; initial JS ~271 kB (three 924 kB loads on demand).
- Python 3.12.3 venv at `.venv`; do **not** use `python` or `uv`.
- Parsing model: `out/models/schp-atr-18-int8-static.onnx` (66 MB, gitignored). YuNet: `assets/face_detection_yunet_2023mar.onnx` (228 KB, gitignored). Both fetched by `scripts/fetch_assets.sh`.
- `mediapipe` was removed from requirements: the pose model is `assets/pose_landmarker_lite.task.disabled`, so `detect_pose()` always returns `None` and pose bands/cover measurement are dormant (code and tests remain).
- Deployment: **live** at `https://skin.achijaser.date` (public, no auth). Production runs from the **release clone** `/home/achi/Programming/skinmaker-release` (systemd `skinmaker`); dev checkouts are the DSH checkout and the Codex clone. Tunnel `skinmaker` UUID `866fd5b7-5046-4fd7-80a1-2f7b0ae30502`; `cloudflared-skinmaker` and `skinmaker-cleanup.timer` active + enabled.
- CI/CD: self-hosted runner `skinmaker-home` (label `skinmaker-deploy`) runs `.github/workflows/deploy.yml` on every merge to `master`; auto-merge is enabled after 1 approval (`gh pr merge --auto --rebase`).
- Codex devbox: Docker container `skinmaker-codex`, SSH on tailnet `100.110.156.108:2222`, separate workspace `/home/achi/Programming/skinmaker-codex`; verified 513 tests at the time + app health. The GUI's remote-project mode requires the remote CLI, so the host runs with `INSTALL_CODEX=1` (`codex-cli 0.164.0`); auth is pending. Partner key/Tailscale invite and the GUI connection are pending user actions.
- 2026-10-27: 메인 화면 `<h1>` 은 `마인크래프트 스킨 메이커` (PR #13 에서 `환영합니다!` 로 바꿨다가 이후 커밋에서 대체됨). 로컬 프리뷰는 `uvicorn` 이 저장소 루트 `.env` 를 자동으로 읽으므로(실제 환경변수 우선, pytest 제외) `set -a` 없이 `.venv/bin/python -m uvicorn backend.app:app --host 0.0.0.0 --port 8002` (8001 은 프로덕션 릴리스 클론) 또는 `cd frontend && npm run dev -- --host` (5173, ufw 허용됨).
- 2026-10-27: `SKINMAKER_TRANSPORT=mock` 만으로 로컬 생성이 끝까지 동작하도록 mock 기본 시나리오 추가 (PR #18, `skinmaker/vlm/mock.py` 의 `DEFAULT_SCENARIO` + `get_transport()` 주입; 테스트 주입 경로는 불변).
- 2026-10-27: 요청 경로 견고성 (PR #19) — `TransportError`(키 누락)를 500 대신 503 `ai_unavailable` 로 구조화, health 는 네트워크 프로브 없이 `configured()` 만 사용, RateLimiter 가 창당 1회 sweep 으로 만료 키 제거, YuNet 안내 메시지의 `None`/mkdir 부작용 제거, `measure` 독스트링 오타 수정.
- 2026-10-27: `.env` 자동 로드 + `frontend/dist` 상시 마운트 (PR #20) — `python-dotenv` 명시 의존성, 빌드 전에는 404·빌드 후 재시작 없이 서빙. `:8765` 수동 스모크에서 `set -a` 없이 health mock + 생성 200.
- 2026-10-27: 웹 slim 체형 (PR #21) — `skin_model=classic|slim` 폼/응답, `build`·`steps_sheets`·3D 뷰어 지오메트리 배선, UI 선택. 잘못된 값은 400 `bad_model`. 포즈는 계속 휴면.
- 2026-11-04: "스킨 변환하기" 버튼이 요청을 아예 보내지 않던 버그 수정 — `onClick={handleGenerate}` 가 클릭 이벤트를 `cropBox` 로 넘겨 `JSON.stringify` 가 try 밖에서 던졌고, 가짜 진행 타이머만 92% 를 향해 기어갔다. 이제 진행바는 SSE 실제 진행률만 쓰고, SSE 에러 객체 메시지·`no_face` 크롭 모달도 처리한다. 업로드 전 1600px 로 축소(`shrinkImage`).
- Git: `master` includes the PR #1–#12 setup wave (hygiene, CI/agent workflow, deployment, Windows, devbox, auto-deploy) plus the later rendering, attribute-mask and editor work through PR #105 (owner-only per-skin editor; no-photo retention in #103; daily conversion stats). Branch protection requires `test`, `test-windows`, `web`, 1 approval, linear history; admins can bypass for ops. `opencode.jsonc` is deleted and gitignored by the user.

## 3. Repo hygiene that landed (PR #1)

- Untracked **253 generated skin PNGs** under `backend/static/` (the folder is gitignored; the app recreates it). Local `backend/static` was purged (~547 MB).
- Untracked **70 held-out photos** (public repo) and moved them to `out/heldout-photos/` (gitignored). History was **not** rewritten; old commits still contain them.
- Removed `app.log`; added `*.log` to `.gitignore`.
- Moved `website_output_images/` → `docs/assets/screenshots/`; moved `frontend/public/mockups/` → `docs/design/mockups/` (not referenced; no longer shipped in `dist`).
- Moved `handover.md` → `docs/handover.md`; moved the one tracked ledger to `docs/ledger/`.
- `requirements.txt` is runtime only; `requirements-dev.txt` adds pytest/httpx; `requirements-parsing.txt` was merged (onnxruntime is runtime).
- Added `.env.example` and `tests/fixtures/README.md`.
- Deleted the broken Pages workflow and disabled GitHub Pages (it deployed the repo root, not the app, and 404'd).
- Deleted the two `ci-sync-*` branches that contained a secret-dumping workflow (runs were blocked; no secrets existed).

## 4. CI + agent workflow (PR #2, merged)

- `.github/workflows/ci.yml`: `test` (Python 3.12, `requirements-dev.txt`, YuNet only, `pytest -q`) and `web` (`npm ci`, lint, build). Tests run in ~10 s without the SCHP model.
- `AGENTS.md` + `.github/pull_request_template.md`: branch/PR rules, never-commit list, worktree/port guidance, deploy rules.
- `scripts/dev_setup.sh`: fresh clone/worktree setup (symlinks `.env`, `out/s0_photos`, `out/models` from the main checkout; fetches YuNet; optional `--with-schp`).
- `vite.config.js`: `VITE_API_TARGET` override for a second local backend port.
- Two tests were made model-independent: the jeans-rule backend tests stub a zero mask; `test_parsing` uses a dummy model path with a fake session.
- Branch protection is enabled on `master`: PR + 1 approval + required `test`/`test-windows`/`web`, linear history, no force-push. Admins can bypass for bootstrap/ops (`enforce_admins=false`).

### Windows development (PR #5)

- `test-windows` runs the same suite on `windows-latest`; it is a required check.
- Native Windows: `py -3.12 -m venv .venv`, `.venv\Scripts\python.exe`; `.sh` scripts require Git Bash (or WSL2, recommended).
- Upload temp file now uses `mkstemp` + close before `inspect` (`NamedTemporaryFile` cannot be reopened on Windows); `test_render` reads JSX as UTF-8; `.gitattributes` forces LF.
- For local UI without a Gemini key: `SKINMAKER_TRANSPORT=mock` in `.env`.
- Windows users open PRs and never deploy; deployment/retention stay on the Linux host.

## 5. Deployment hardening (PR #3, merged)

- `backend/limits.py` + `backend/app.py`: 15 MB upload cap (413) and 6/min/IP in-process limiter (429); `CF-Connecting-IP` is trusted only from loopback. Tests: `tests/test_limits.py`, two backend contract tests, `tests/conftest.py` disables the limiter for the rest of the suite.
- `deploy/`: `skinmaker.service` (uvicorn on `127.0.0.1:8001`), `cloudflared-skinmaker.service` (tunnel `skinmaker`), `skinmaker-cleanup.service`/`.timer` (weekly retention), `skinmaker.yml.example`.
- `scripts/deploy.sh` (master-only pull → pip → build → test → restart → health) and `scripts/cleanup_static.sh` (retention).
- `docs/deployment.md`; footer notice for the public demo and retention. 513 tests.

## 6. Host setup (done 2026-10-26)

- Tunnel `skinmaker` created; DNS `skin.achijaser.date` points at it. Config `~/.cloudflared/skinmaker.yml` (mode 600) → `http://127.0.0.1:8001`.
- **Gotcha:** `cloudflared tunnel route dns/info/validate` read the default `~/.cloudflared/config.yml` (`quartz-me`) unless `--config` is passed **before** the subcommand. The first DNS route went to `quartz-me`; fixed with `cloudflared tunnel --config ~/.cloudflared/skinmaker.yml route dns --overwrite-dns skinmaker skin.achijaser.date`. Documented in `docs/deployment.md`.
- Units installed and enabled: `skinmaker`, `cloudflared-skinmaker`, `skinmaker-cleanup.timer`.
- Verified: root/health 200, real upload 200 with skin/input/steps URLs, public static assets 200, no-face 422, 16 MB 413, 429 after the 6/min limit (restart resets the in-memory limiter). `scripts/deploy.sh --no-pull --skip-tests` verified.
- Not done: Cloudflare WAF rate-limit rule (dashboard-only; no API token used), and a reboot test (services are `enabled`; reboot and recheck when convenient).

## 7. Codex devbox (PR #7; CLI enabled on this host)

- `deploy/dev/`: Python 3.12 + Node 24 + git/gh/rsync/sshd. Default `INSTALL_CODEX=0`; **this host runs `INSTALL_CODEX=1`** because the Codex GUI's remote-project mode requires the remote CLI (`codex-cli 0.164.0` at `/usr/bin/codex`).
- Separate clone `/home/achi/Programming/skinmaker-codex` mounted at `/home/dev/workspace`; **not** the production checkout. Container has no production `.env`, Docker socket, systemd, or cloudflared credentials.
- SSH is key-only on `100.110.156.108:2222` (tailnet only); 4 GB / 2 CPU / 1024 pids; `no-new-privileges`.
- Host setup: `./scripts/devbox_setup.sh --key /path/to/codex.pub` (clone, `.env` mock, bootstrap inside the container, compose up). It preserves `INSTALL_CODEX`; re-run if `tailscale ip -4` changes.
- Verified: SSH, `codex-cli 0.164.0`, `pytest -q` 513 passed (5.5 min with SCHP), `npm run build`, uvicorn health `ok` / root 200 with mock, port/limits.
- Pending user actions: add the partner's public key (a test key is currently authorized); partner adds the remote project in the Codex GUI and runs `gh auth login`; if the GUI asks for remote auth, `codex login --device-auth`.
- Production access is intentionally allowed for this trusted person via `ssh achi@<tailnet>`; deployment still happens on the host.

## 8. Auto-merge + auto-deploy (PR #12, 2026-10-27)

- **Release clone**: `/home/achi/Programming/skinmaker-release` (separate from DSH `/home/achi/Programming/skinmaker` and Codex `/home/achi/Programming/skinmaker-codex`). Own venv, `.env`, `backend/static`, `out/models`, `assets`, `frontend/dist`; systemd `skinmaker` runs here. The DSH checkout now has a mock `.env`.
- **Self-hosted runner**: `/home/achi/actions-runner`, service `actions.runner.narae1073-minecraft-skinmaker.skinmaker-home`, labels `self-hosted, linux, skinmaker-deploy`; online. It runs only `.github/workflows/deploy.yml` (`push: master`, `workflow_dispatch`), which calls the release `scripts/deploy.sh` (pull → pip → npm ci/build → pytest → restart → health).
- **Auto-merge**: repo setting `allow_auto_merge=true`; PRs need 1 approval + CI. Agents run `gh pr merge --auto --rebase` after opening; the other person/agent approves; GitHub merges and the deploy workflow runs.
- **Manual fallback**: `cd /home/achi/Programming/skinmaker-release && ./scripts/deploy.sh`.
- **Verified**: production switched to release; public `/` and health 200; runner online. The first auto-deploy is the merge of PR #12.
- **Security note**: the runner is persistent on a public repo. Only workflows merged to `master` can use the `skinmaker-deploy` label; no PR workflow targets it. Branch protection + 1 approval remain the gate.

## 9. Known issues / backlog

- Pose path is dormant (model disabled, mediapipe removed). Re-enable deliberately: install `mediapipe`, restore `assets/pose_landmarker_lite.task`, re-add `requirements-pose.txt`.
- S2 `top_garment` distinction (polo/shirt/tank) remains the weakest field.
- Editor expansion (live re-render, outfit/skin-tone options) is deferred; the option seam is in `SkinEditor.jsx`.
- Deferred minors from the 2026-10-13 review (sidebar steps image, flatUrl guard, hard |Δ| in jeans test, eval tolerance) still apply.
- Public no-auth deployment: rate limit + upload cap + retention are the mitigations. Revisit Cloudflare Access if abuse appears. The Cloudflare WAF outer rate-limit rule is still manual.
- Branch protection requires 1 approval; admins can bypass (`enforce_admins=false`) for bootstrap/ops. Use `gh pr merge --admin` only for setup/ops, not feature work.
- Old held-out photos remain in public git history; revisit only with a coordinated history rewrite.
- Codex devbox: the GUI's remote-project mode requires the remote CLI; this host runs `INSTALL_CODEX=1` with `codex-cli 0.164.0`. Auth is not configured yet; if the GUI asks, run `codex login --device-auth`. SSH host keys persist in the `skinmaker-codex-ssh` volume (ED25519 `SHA256:RG3rzByQ6WVLf5Li6xr+KMgzJQvm0t6SUUPCpVFGTps`), so rebuilds no longer change the fingerprint; delete that volume only if you accept a new host key. The workspace `.venv` is container-specific; do not run host `dev_setup.sh` on that clone. A test key is currently in the authorized_keys file; add the partner's key with `scripts/devbox_setup.sh --key`.

## 10. Working norms (do not violate)

- TDD: fail first → minimal implementation → green. Run commands unpiped and check exit codes.
- `npm run lint` before frontend commits.
- Policy/constant changes need a recorded A/B baseline.
- Generated files, `.env`, and models are never committed.
- Short-lived branches + PRs; never push `master` after protection is enabled.
- Update this document at the end of a session; put task evidence in the PR description.

## 11. Records map

- Design specs/plans: `docs/superpowers/specs/`, `docs/superpowers/plans/`
- Ledger: `docs/ledger/`
- Screenshots: `docs/assets/screenshots/`
- Design mockups: `docs/design/mockups/`
- Deployment: `docs/deployment.md`
- Codex devbox: `docs/devbox.md`
- QA render: `docs/qa-render.md`
- This document: `docs/handover.md`

## 12. Session update (2026-10-27)

- 2026-10-27 (seven-issue cleanup, PR #19–#21): combined integration branch (PR #19 + #20 + #21) `pytest -q` → **534 passed in 191.52s** (통합 브랜치 당시 측정; 개별 PR 머지 후 master 535); `npm run lint` exit 0 and `npm run build` green (existing chunk warning). Manual uvicorn on `127.0.0.1:8766` with `SKINMAKER_TRANSPORT`/`SKINMAKER_PARSING` unset (no `set -a`) returned health `{"status":"ok","transport":"mock (오프라인)"}` and a slim generation HTTP 200 (`skin_model=slim`; 0 slim validation problems, 41 classic problems proving the 3px geometry). Risks: slim viewer mesh dimensions have no browser/phone visual check in this container; `/health` now reports configuration, not upstream reachability; merge order 19 → 20 → 21 expected, with handover updated in #21 after a combined run.

- PR #17 follow-up: explicitly center camera/conversion button text horizontally and vertically at widths ≤720px using flex alignment and centered multiline text. Reduce horizontal padding and allow long words to wrap so labels fit narrow panels. Frontend lint/build and whitespace check validate the change; phone visual check remains manual.

- PR #17 follow-up: use the user-supplied 1080×1920 PNG (`frontend/public/wallpaper-mobile.png`) as the mobile background at widths ≤720px, keeping the desktop wallpaper. Original attachment copied without editing; existing cover/center behavior applies. A/B: previously all widths used `/wallpaper.png`; now mobile uses `/wallpaper-mobile.png`. Frontend lint/build and whitespace check validate the change; phone visual check remains manual.

- PR #16 merged and deployed successfully (deployment run 40453371519); required test/test-windows/web checks passed and public health returned ok. Follow-up mobile UI: at viewport widths up to 720px, hide the site QR link and stack the filename below the centered file-selection button. Above 720px retain the desktop layout. A/B: QR previously visible and picker inline at all widths; now the two requested mobile-only changes apply. Verification: frontend lint/build and whitespace check; physical phone visual verification remains manual.

- GitHub authentication completed; branch `feat/camera-upload-preview` pushed and PR #16 created: https://github.com/narae1073/minecraft-skinmaker/pull/16 . Frontend lint/build passed; full local pytest final output could not be recovered after the process session disappeared, so required CI must establish the suite result. Device/browser checks remain manual. Deployment awaits one review approval, green CI, and merge; do not bypass protection.

- Upload attempt: changes committed on `feat/camera-upload-preview` and rebased on `origin/master` (`98836b6`). User explicitly approved pushing to public `narae1073/minecraft-skinmaker`, but push failed because GitHub credentials are absent; `gh pr status` also requires `gh auth login`. No remote branch/PR/deployment was created. Final frontend lint/build passed; full `.venv/bin/python -m pytest -q` was started and remains pending at this handoff. After authentication, finish checking the suite, push, create/attach PR with evidence, and follow required approval/CI before auto-merge.

- Made setting labels bold to distinguish control names from help text; inline checkbox help remains normal weight, as do detailed `.config-help` paragraphs. Validation: frontend lint/build.

- Refined upload-panel alignment with shared CSS subgrid rows: camera guidance and file-picker controls center vertically in the same top row, while both action buttons stretch across the same bottom row. Replaces independent flex layouts so wrapped camera guidance cannot shift one button independently. Validation: frontend lint/build and whitespace check.

- Aligned camera/conversion action buttons at the bottom of their equal-height upload panels and added “PC 웹캠 또는 모바일 카메라로 촬영할 수 있어요.” above the camera button. Both buttons share a minimum height (48px desktop / 72px narrow layouts). Verification: frontend lint/build and whitespace check.

- Corrected file-picker centering: replaced visible native file input (with browser-dependent trailing space) with a centered button/filename group backed by a hidden native input. Long names truncate inside the panel; the full filename and thumbnail remain below. Frontend lint/build validation recorded with this change.

- Added `SelectedPhoto.jsx` to display a 56×56, uncropped original-photo thumbnail immediately left of the selected filename. Works with file picker and camera photos using local object URLs; URLs are revoked on replacement/unmount. Frontend lint/build passed (existing bundle warning); browser visual check remains manual.

- Added `SkinPreview.jsx`: successful generation opens a native modal with a rotatable 3D result, candidate selector when multiple skins exist, explicit PNG download link, and a no-download close action. Escape closes; results/history remain available, with a reopen button. Underlying result viewers mount after the preview closes to avoid duplicate active 3D canvases. Shared generation flow also covers camera photos. Frontend lint/build passed; physical/browser interaction has not been exercised here.

- Reworded four generation settings with visible, `aria-describedby`-linked Korean help: 노이즈 강도 → 픽셀 질감, 머리 형태 → 헤어스타일 표현, 머리 대칭 → 머리 좌우 모양, L2 머리 → 머리카락 볼륨. Simplified option labels, documented mask fallback and symmetry applicability, and allowed controls to wrap on narrow screens. Behavior/defaults/API values remain unchanged. Verified descriptions against `render.py` and `hairstencil.py`; frontend lint/build passed (existing chunk warning).

- Added a mobile-access QR/link beside the title using locally rendered `qrcode.react` SVG with a four-module margin. User chose the production site as destination. URL baseline A: no QR. B: Vite development or loopback host → `https://skin.achijaser.date`; deployed non-loopback host → `window.location.origin`, refreshed on page load so scheme/hostname/port changes are reflected without rebuilding. Development localhost URLs are never encoded. This does not establish network reachability for arbitrary hosts.
- QR verification: `npm run lint`, `npm run build`, and `git diff --check` passed; real phone scanning has not been exercised. `npm audit --omit=dev --json` reports zero vulnerabilities; full audit reports one high-severity advisory in existing dev-only `zod` (unrelated to the added QR dependency). Existing bundle-size warning remains.

- Centered the file picker horizontally within the right upload panel using intrinsic width and `align-self: center`, retaining the panel-width cap.

- Desktop camera support: `CameraCapture.jsx` opens a native modal dialog, requests video only, shows webcam preview, and captures a JPEG into the existing selected-file state. Mobile keeps the native capture input. Closing/capturing/unmounting releases camera tracks, including late permission responses; denied permissions/missing devices show a file-selection fallback.
- Webcam verification: frontend lint/build and `git diff --check` passed (existing chunk-size warning). Physical camera capture and browser permission UI have not been exercised in this remote container. Webcam requires HTTPS or localhost; test using Chrome on the user's PC, allow camera, capture, then convert. Also check deny permission, close/Escape, and mobile native capture.

- Follow-up upload layout: split the upload controls into two equal-width dashed panels, camera on the left and file picker plus conversion button on the right. Selected filename remains below both panels.

- Added “카메라로 사진 찍어 업로드” immediately left of the conversion button, with equal-width action buttons. A separate hidden image input requests the rear camera (`capture="environment"`) on supporting mobile browsers and feeds the existing file selection/upload flow. The selected filename is shown for both upload sources; conversion remains a separate user action.
- Camera button verification: `cd frontend && npm run lint` and `npm run build` passed; `git diff --check` passed. Existing large-chunk build warning remains. Physical mobile camera behavior has not been verified and depends on browser support (desktop falls back to file selection).

- Updated the main webpage heading in `frontend/src/App.jsx` to “마인크래프트 스킨 메이커”. Replaced the current “환영합니다!” heading with the requested title after rebasing on the latest `origin/master`.
- Verification: `cd frontend && npm run lint` passed; `cd frontend && npm run build` passed (Vite emitted the existing large-chunk warning).
- Risk: none identified; frontend build output remains generated and gitignored.

- 2026-10-27: mock 기본 시나리오 드리프트 수정 + 테스트 수 갱신. `DEFAULT_SCENARIO` 가 `beard`/`inner_top`/`neckwear` 를 빠뜨려 `SKINMAKER_TRANSPORT=mock` 실행마다 `uncertain=(beard, inner_top, neckwear)` 가 보고됐다 (주석은 플래그가 없다고 서술). 세 필드를 `none` 으로 채우고 회귀 테스트 `tests/test_s2.py::test_default_scenario_has_no_uncertain_fields` 를 추가했다 — 수정 전 시나리오에서 실패하고, `is_uncertain(validate(DEFAULT_SCENARIO)) == ()` 와 이중 질의 `classify` 의 `uncertain == ()` 를 함께 고정한다. 테스트 수는 이 브랜치(origin/master + 이 수정) 기준 **516** — README 의 513 은 PR #18 이후 두 테스트 뒤처져 있었고 handover 의 515 는 master 값이었다. `integration/seven-issues`(PR #19–#21 포함) 에서는 535 이므로, 그 PR 들이 머지되면 수치를 다시 갱신한다. 검증: `.venv/bin/python -m pytest -q` → **516 passed** (2:59).
- 2026-10-27: L2(오버레이) 헤어를 실루엣 복제에서 연결된 테이퍼 셸로 개정. 기존 L2 는 L1 머리 실루엣을 그대로 복제해 3D 에서 머리 전체가 불투명 블록으로 보였다. 이제 L1 이 실루엣 전체를 담당하고 L2 는 (a) 정수리 캡, (b) 앞면 크라운 밴드+사이드록+눈 위 가닥, (c) 옆/뒤 2행 캡 + 면별 4개 가닥(열마다 0-2행 짧아져 끝단이 불규칙), (d) 몸통 성긴 드레이프만 그린다. 모든 L2 픽셀은 같은 면의 이웃과 4-연결이라 떠 있는 1px 블록이 없고, 눈(4-5행)은 덮지 않는다. 톤은 L1 대비 밝게(1.10, 정수리 1.06) 해 층이 읽히게 했다.
- 공유 지오메트리: `frontend/src/skinModel.js` 로 UV rect/박스 생성을 추출 — 3D 뷰어와 QA 하네스가 같은 모델을 쓴다(기존 `test_viewer_js_uv_rects_match_layout` 검사 대상도 이 파일). 뷰어의 자동 회전/조명/머티리얼은 불변.
- QA 도구: `skinmaker/qarender.py` (+`frontend/qa/render.{html,js}`) — 헤드리스 Chrome 으로 약한 원근(fov 12°, 거리 24) front-right(+24° yaw/+30° pitch)와 back-right(+204°/+30°)를 렌더해 `front_right.png`, `back_right.png`, `contact_sheet.png`, `render.json` 을 쓴다. 사용법/카메라 계약은 `docs/qa-render.md`. 로컬 바이너리 스모크 테스트는 CI 에서 skip.
- 서브에이전트 시각 QA: 위 두 이미지로 1회전 — PASS. 보고서는 "L2 실루엣은 여전히 solid"라고 관찰했는데, 이는 L2 틈으로 같은 색의 L1 이 보이기 때문이고 텍스처 수준에서는 L2 137 vs L1 736 불투명 픽셀(약 19%)이다. 지적된 것은 기존 렌더러의 sub-pixel AA 이음새뿐이며 헤어 레이어 결함은 없다고 판정했다.
- A/B: 같은 사진/시나리오에서 수정 전에는 머리 전체가 단색 셸(정면 이목구비만 노출), 수정 후에는 정수리 볼륨 + 불규칙 끝단/가닥이 보이고 L1 이 아래에서 비친다. 골든 해시 재기록(2026-10-27). 검증: `pytest -q` → 539 passed(로컬, 브라우저 스모크 포함), `npm run lint`/`npm run build` green, `git diff --check` clean. 이 브랜치는 PR #19–#21 병합 후 `master` 기준이며 539 passed.

- 2026-10-27 (Git 감사): #19–#23 머지 후 테스트 수 갱신 커밋(b40ad7f/d56ab99/6a1044d)이 일괄 문자열 치환으로 무관한 값을 오염시켰다 — `ED25519`→`ED25539`, 배포 run `40453371519`→`40453371539`, 과거 세션 실행값 516/535→539. 해당 값을 원복했고, 세션 기록의 실행값은 측정 시점 기준으로 유지한다(현재 수치는 §2/README만 갱신). 현재 657 는 `pytest --collect-only -q` 로 확인했다. 교훈: 수치 갱신은 문맥별로 하고 일괄 치환하지 않는다.

- 2026-10-28: 하체 생성 정책 개편(jeans 기본·드레스·치마 밑단) + 배치 QA 도구.
  - 원인: 상반신 jeans 기본은 있었지만 (a) VLM bottom 결측 시 파서가 '하체 옷'과 '맨다리'를 구분하지 못해 `lower_body_seen=True` 하나로 뭉뚱그렸고, (b) `top_garment=dress` 는 명시적 가드로 `none`(맨다리), (c) 치마는 `BOTTOM_ROWS["skirt"]=(1,9)` 고정 1행이었다.
  - 증거/정책: `ObservedColors` 에 `lower_body_clothed`(5/6/7), `lower_body_bare`(12/13), `fullbody`(`quality.is_fullbody`), `skirt_hem_rows`, `skirt_sample`(5), `dress_sample`(7) 추가. `resolve_bottom_ex`: dress→`dress`(전체 다리), bottom 결측/빈값/null/none → clothed면 측정 바지, bare면 맨다리(D3 유지), 상반신/판단불가면 **jeans 기본**, fullbody+판단불가면 `none`. skirt→측정 hem, 유효 skirt/jeans/pants/shorts는 그대로.
  - 렌더: dress 는 0-8행을 드레스 색/패턴(몸통에서 v+12 연속)으로 채우고 hem 음영; skirt 는 측정 hem까지 치마색(마스크 색 우선)+hem 음영, 그 아래 피부; jeans/pants/shorts 경로 불변. hem 은 신발 시작선으로 정규화(발끝 기준이면 미디가 허벅지로 잘림)하고 skirt 픽셀이 옷의 20% 미만이면 옷 전체(Pants/Dress 오분류) 밑단을 쓴다.
  - 배치 도구: `skinmaker/batch.py` — 재귀 수집, resume, `--single`, `--replay`(저장된 VLM JSON 재처리, API 0회), `--render`, `result.json`/manifest/`qa_selection.json`, `compare.png`([원본|front|back]). 사용법은 `docs/qa-render.md` 확장.
  - Curated QA(37장 = 25 skirt + fixed10 + extras, Gemini 3.1 double): 33 ok / 4 no-face. 서브에이전트 3청크: upper-body jeans PASS, skirt 커버리지 PASS. 1차에서 미디 3장(401/404/419)이 짧게 렌더 → 신발선 정규화 후 5장 재검 **HEMS PASS**. dress 실사진 쌍은 없음(VLM이 dress 로 분류한 사진 0) — dress 는 unit/API 테스트로 고정.
  - General accuracy: 서브에이전트 FAIL — whites/creams 회색화, 피부 톤 어둡게, floral/plaid 소실·오배치(image413/421). 이는 하체 정책이 아니라 기존 색 측정/패턴 스키마(패턴 필드 1개)의 한계다. 후속 과제로 남긴다.
  - Full validation(2026-10-28, 277장 single query, Gemini 3.1, quota top-up 후): **236 ok / 41 no-face / 0 error**. 결정론 감사 0 실패 — default jeans 22장(모든 다리 9행 jeans), dress 5장(전 다리 커버, 렌더 육안 확인), skirt 33장(밑단 위 천/아래 피부). 신규 skirt 12장도 렌더 확인. image315(VLM skirt 인데 Skirt 픽셀 0·Dress 15%)는 knee fallback(6행)으로 보정. General accuracy 한계(색/패턴)는 별도 과제로 유지. (release `.env` 키는 환경변수로만 사용, 출력/커밋 없음.)
  - 검증: `pytest -q` → **567 passed**(3:22, 로컬). 프론트 변경 없음. 테스트: resolver/evidence/hem/render/batch/backend 계약.

- 2026-10-28 (패턴 충실도·크롭 천·유사도 스코어링, Phase 1–3):
  - graphic: 세부 정보 없는 graphic 태그가 그리던 `#f2f2f2` 4x4 사각형 제거. 크롭 천이 있으면 앞면에 적용하고, 없으면 측정 상의색 plain.
  - 두께: stripe/check/plaid 의 고정 2px 주기를 **1px 기본**으로 바꾸고, 몸통 run-length 로 측정한 `stripe_px`(1–3) 를 적용. 측정 불가는 1px.
  - 크롭 천(`skinmaker/texture.py`): SCHP 마스크 → 마스크 밀도×분산 최적 패치 → 8x12/4x12 → 12색 median-cut. HF 복잡도 게이트(플로럴 23.5·플레이드 20.1·흰 티 7.2·청바지 3.4, 임계 10). 상의는 VLM 복잡 pattern 또는 HF≥10, 하의는 HF≥10. 캔버스 미러가 좌우 팔다리 대칭을 유지. `ObservedColors.top_texture/bottom_texture`.
  - 스코어링(`skinmaker/score.py`): compare.png 를 VLM 에 보내 head/top/bottom/overall 1–10 + issues, worst→best ranking, resume/--jobs/--repeat, `out/qa_scores.json`. 문서는 `docs/qa-render.md`.
  - A/B(3-worst): image413 4.75→**6.0**(bottom 2→5), image421 4.5→**5.5**(bottom 3→4), floral dress 306 4.75→**6.0**(top 3→6, overall 4→6). 테스트 **588 passed**.
  - Phase 4(구조 태그 스키마 + zipper/button/collar/pocket 드로어)는 다음 단계.

- 2026-10-28 (Phase 4, 하이브리드 구조):
  - VLM 스키마 확장: `closure_type`(none/zipper/buttons), `collar_type`(none/crew/v_neck/shirt/hood), `pocket_type`(none/patch), `symmetry`(symmetric/asymmetric), `pattern`+floral. top=none → 구조 필드 none 교차 규칙. 테스트 고정값/mock 기본 시나리오 갱신, Gemini 스키마/prompt 테스트 추가.
  - `skinmaker/structure.py`: 1px 지퍼(중앙 4열, 교대 이빨), 단추(u4 행 1/4/7/10 + placket u3), 칼라(crew/v/shirt/hood), 패치 주머니(1px 외곽). 크롭 천/패턴 위에, 긴 머리 드레이프 아래에 오버레이. VLM 태그가 없거나 none 이면 no-op; 셔츠 칼라+closure none 은 단추로 보수적 보정(지퍼 임의 추정 금지).
  - 크롭 개선: 창을 옷 bbox 중앙 35%로 고정(폰/손 오염 제거), 상의 크롭은 VLM pattern 복잡일 때만(흰 셔츠 주름 HF 10.2 오탐 방지), 하의는 HF 게이트 유지.
  - 실사진 A/B: 버튼 셔츠(연한 셔츠+placket/단추), 지퍼 재킷(1px 금속 지퍼), 블레이저(단추+패치 주머니), 플로럴 드레스(크롭 유지; 구조 태그 없음). 렌더는 `out/qa_structure_render2/`.
  - 테스트: `pytest -q` → **595 passed**. Phase 5: 277 재분류 **236 ok / 41 no-face / 0 error** → 236 렌더 + **236 스코어 / 0 error**. mean **5.87**, median **6.00** (head 5.81·top 5.84·bottom 6.07·overall 5.74), worst 2.25(images8/image142), best 8.75(141/146/161/169). `out/qa_scores.json`(gitignored) worst→best. 다음 우선순위: 피부톤 71·헤어색 63·안경 47·모자 ~28 이슈.

- 2026-10-29 (피부 톤): 아랫볼(수염·입술·긴머리) 표본이 피부를 어둡게 만들던 문제.
  - `measure_skin`: 코+윗볼(수염이 닿지 않는 영역)의 밝은 60% 중앙값을 영역별로 재고, **가장 밝은 유효 영역**을 선택. 난색 필터(R>G>B, 채도 0.035–0.60, 휘도 0.08–0.97)로 머리카락·장신구·회색 그림자를 거른다. 선택 휘도 <0.28(야간·역광)이면 기존 아랫볼 최빈색으로 폴백. WB 앵커는 기존 아랫볼 그대로(과보정 방지).
  - 표본 변화: messi5 `#8d7365→#b99692`, images10 `#b5756a→#de9b8f`, images15 `#e0b59d→#e9d6c5`, lena `#e27876→#ecb3aa`; 어두운 피부 images8 `#73635e→#6e5649`(난색 유지), image417/158(그늘·야간)은 기존값 유지.
  - A/B(10장 × 3회 중앙값): mean **4.38→4.62**, head **4.40→4.60**. images10 6.5→**8.0**(head 4→6), messi5 3.5→**4.25**(head 4→6), images15 3.25→**4.0**; images8/417/158/people/istock 유지. image141 8.75→8.0은 회귀(피부 외 요인 혼재).
  - 테스트: `pytest -q` → **598 passed**. 전체 236 재랭킹(동일 4축 rubric): mean **5.87→5.89**, head **5.81→5.90** (top 5.84→5.83·bottom 6.07→6.09·overall 5.74→5.75). 80 개선/74 악화/82 동일. skin 이슈 76→56, 'darker' 106→88, 'grey' 48→59. 표적: images10 8.0, messi5 4.25, images15 4.0. 회색/과보정 여지는 후속(채도/하이라이트 선택).

- 2026-10-29 (채도/하이라이트 패스): 밝기 최대 선택이 회색 하이라이트를 고르던 문제.
  - `measure_skin` 선택을 `0.5*lum + 1.5*chroma`(밝은 회색 감점)로 바꾸고, 채도 하한 0.05, 이마는 볼·코의 채도<0.10 또는 휘도<0.40일 때만 후보에 추가. 599 tests.
  - Full 236 3-state: mean old **5.87** / lightest **5.89** / sat **5.91**; head 5.81/5.90/5.90; bottom 6.07/6.09/6.18. sat vs lightest 57 개선/52 악화/127 동일. grey 48/59/**50**, skin 76/56/**60**, darker 106/88/**94**.
  - 표적: images10 8.0, messi 4.25, image410 5.0(light 4.25), ex3 4.75, image118 6.5; images15 3.25(light 4.0), lena 2.75, 417 3.25. 다음 우선순위는 여전히 헤어/안경/모자(이슈 다수).

- 2026-10-29 (헤어 L1/L2 구조 수정):
  - 원인: `render_head` 가 bottom 면을 항상 피부로 채움(205/236 스킨 bottom hair 0); `HairStencil.body_rows`/render cap 6, rule body_rows 0; L2 는 4열만 칠하는 sparse 셸이라 224/236 에서 인접 열 단차 8; L2 는 스타일 입력 없이 고정.
  - 수정: bottom 은 v0=앞(턱)·v7=뒤로 확인 후 뒤쪽 footprint 만 L1/L2 에 칠함(길이별 1/2/3/4행, 턱 피부 유지). `effective_hair_length`/`target_body_rows` 로 VLM long→6, very_long→10행(마스크 증거 최대 12), rule 폴백도 동일. L2 는 실루엣 전체를 채우는 solid 셸(알파 구멍 0), 세로 가닥 톤. 긴 머리 앞머리 2행 추가, body drape solid.
  - QA: `qarender --views hair` (front/back/bottom/right-side), `hairreport` 결정론 검사(bottom/구멍/점프/drape), `docs/qa-hair.md` 프롬프트. 10장 before/after: bottom 24/24, L2 holes 0(8/10), body long 6-12행; bald/dark-skin 2장은 리포트 한계/기존 bald 오류.
  - `pytest -q` → **608 passed**. Phase 4(스타일 스키마/드로어)는 다음 PR.

- 2026-10-29 (헤어 Phase 4, 스타일 스키마/드로어):
  - VLM 스키마 `hair_style`: short/pixie/bob/long_straight/long_wavy/curly/ponytail/bun. 값이 없거나 강제되면 길이에서 bob/long_straight/long_wavy 로 폴백(성별 추론 없음). mock/fixture/prompt/schema 테스트 갱신.
  - 스타일 드로어: short/pixie 0행 드레이프·2행 프린지, bob 3행 프린지·0행, long_straight 6행, long_wavy 8행+열별 1행 웨이브, curly 5행, ponytail 0행+뒤 중앙 2×5 strip, bun 0행+뒤통수 4×3 밝은 번. L2 solid/구멍 0 유지.
  - 실사진 10장 VLM 태그: long_straight 4·short 1·curly 1·long_wavy 1·ponytail 1·bun 2. 4-view 렌더 `out/qa_style_views/`. 테스트 **610 passed**. PR #28 위 스택(PR #29), merge 순서 28→29.

- 2026-10-29 (헤어 bang/front-back 재수정):
  - 원인: ① mask front 내부 1px 피부 구멍(ex5 row1) ② hairline row3 피부선(images18) ③ body_rows 하나를 앞/뒤가 공유, 앞은 2행 고정 ④ mask body_rows 12가 style 목표를 덮어 전신 back.
  - 수정: `close_front_holes`; full-fringe 스타일은 3-4행 전체를 채움(bob/long/curly 4, short/pixie 3, ponytail/bun 2). `style_drape` front/back 분리(long_straight 5/5, long_wavy 5/6, curly 3/4), back cap 6, 마스크 증거는 +1만·rule stencil 은 증거 아님. 앞 chest 는 바깥 2열 full, 안쪽 1열 −1.
  - A/B 10장: front holes 0(3장 4→0), row3 0→8, front chest 2→C-taper 5(long), back 10-12→5/6. hairreport 9/10 clean; people-2562408 만 dark-skin false positive(chin/holes).
  - `pytest -q` → **613 passed**. 4-view contacts `out/qa_hair_fix_views/`.

- 2026-10-29 (코드 무결성/UI 감사):
  - 문서: README/handover §2 의 현재 테스트 수를 **613**(실측 `pytest --collect-only -q`)으로, S2 필드를 8→**13**으로 수정. handover 169행의 539는 PR #19–21 시점의 역사값이라 유지(감사 기록 참고).
  - `texture.py` 의 shadowed `_complexity` 중복(첫 정의가 없는 `_dominant_colors` 참조) 제거. 동작 변화 없음.
  - `CategoryPanel.jsx`: 5필드→13필드 칩/표. hair_style/closure/collar/pocket/symmetry/beard/inner/neckwear 번역 추가, `pattern=floral` 추가. `derived` 파싱을 `=`→`:`로 수정(교차 규칙 `field:old->new`).
  - UI: 배경을 `html:root` 캔버스에 깔고 `min-height`+`background-attachment: scroll` 로 바꿔 긴 페이지 하단까지 덮음(1440x1886 풀페이지 확인). 모바일 upload-section/pannel 의 specificity 문제를 고쳐 세로 스택·버튼 full width 정렬. 원본 사진 다운로드 버튼은 후보 카드와 같은 `.card-actions` 로 중앙 정렬(사진/버튼 center 579px). 390x844/2000, 1440x1886 스크린샷 확인.
  - pose: `mediapipe` 선택 import, requirements 에 없음 — 휴면 상태 유지(의도). :8002 는 dist 를 현재 빌드로 갱신(정적 자산 현재); 백엔드 프로세스는 2일 전 mock 이라 재시작은 별도.
  - 검증: `pytest --collect-only -q` 613, `npm run lint`/`npm run build` green, `git diff --check` clean.

- 2026-10-31 (헤어 좌우 UV): right face 는 u7=앞, left face 는 u0=앞인데 두 side profile 을 같은 u0..7 순서로 써서 viewer-left 옆머리가 앞머리와 거꾸로 붙던 문제.
  - `side_profiles_from_front`: left 는 heights[7]→back 을 u0..7, right 는 heights[0]→back 을 뒤집어 u0..7. rule(상수) 경로는 불변.
  - 테스트: 코너 연속성, 비대칭 프로파일, right 미러. **614 passed**. A/B: `out/qa_hair_side_frontleft.png` (ex5/images28 front-left, before/after).

- 2026-10-31 (헤어 L2 세로 줄무늬 제거): `_l2_color` 가 `u%2` 로 1.20/1.10(정수리 1.12/1.06) 두 톤을 칠해 모든 머리에 규칙적인 세로 줄무늬를 만들던 것을, 균일 `L2_LIFT=1.05` 한 톤으로 교체. L1·L2 실루엣/볼륨은 유지, 색 줄무늬만 제거.
  - 골든 4개 재기록, no-stripe 회귀 테스트 추가. **615 passed**. A/B: `out/hair_stripe_compare.png` (uniform +2%/+5%, L1 match), 실제 렌더 `out/qa_hair_stripe_views/`.

- 2026-10-31 (reference pack — hair L2/eyes/hood): 사용자 제공 64×64 스킨 682장(긴머리 218·짧은머리 319·hood_up 100·hood_down 11; hat 34 제외, full-crown 24만 hood mask)에서 파생 패턴 팩 `assets/reference_pack.json`(22KB)을 만들었다. 원본 픽셀은 커밋하지 않고 라이선스 확인된 tone map/eye mask/hood mask만 저장.
  - Hair L2: 참조별 L2 톤을 열 평균으로 압축(2D 사각 패치 방지)해 damped column tone 적용. 기존 uniform fallback 유지.
  - Eyes: 좌안 template을 우안에 미러, sclera 2–4/iris 2–4만 채택(3 templates). 사진 iris 색으로 recoloring.
  - Hood: `hood` enum `none|up|down` 추가(14필드). up은 full-crown reference 24장에서 만든 **solid** L2 후드(정수리/뒤/옆 full, front 0–2 brim, 3–7 얼굴 opening)에 crown seam·highlight·brim shadow·side frame·shoulder cowl·drawstrings 디테일 + top_alt 트림 + snug/oversized/fur-lined 3 variants (fur는 crown ring 대신 front brim 전체 폭의 연속 band로 제한 — 큐브 edge sliver 제거. 원인은 후드가 아니라 **후드 뒤에 적용되는 noise pass**: 1-3px block noise가 solid crown을 4x4 grid로 보이게 했다. hood overlay를 noise 뒤로 이동해 crown을 solid로 유지. QA subagent가 놓친 이유: QA 렌더에 noise_seed가 없었고 prompt에 pixel hygiene/noise 조건이 없었다. `docs/qa-hair.md` G(pixel hygiene, noise0+50) 추가. pixel QA: front brim 8px 단일 성분, top/side/back light 0); sparse hair mask는 버린다. down은 body L2 cowl. 참조 팩 4 up/2 down.
  - 한계: 참조가 unpaired(사진→스킨 매핑 없음), 코퍼스가 anime/costume 편중, eye/hood 패턴은 1차 근사. VLM/score 재랭킹은 미실행. 테스트 **657 passed**, frontend lint/build green.

- 2026-10-31 (수염 렌더 제거): 사용자 지시 "don't draw beard". `render_head` 의 beard full/stubble 페인트 블록 삭제. `beard` 분류 필드는 API/스키마 호환을 위해 유지하지만 픽셀은 그리지 않는다. `test_beard_is_not_drawn` 추가, full/stubble 모두 턱 6-7행이 피부. **627 passed**.

- 2026-10-31 (production benchmark/roadmap): 원안의 "holdout 스킨 유사도"는 unpaired라 photo→skin 품질 게이트로 부적합하다고 판정. `docs/production-roadmap.md`에 재정의한 goal/gates와 Phase 0–5 기록.
  - `skinmaker/reference_qa.py` + `scripts/build_reference_benchmark.py`: 결정론적 stratified split **550 train / 98 holdout**(hat 34 제외), template shape/structural QA, holdout style-coverage baseline.
  - committed pack을 train-only(550)로 재빌드하고 split metadata를 기록; 98 holdout은 unseen. train-only coverage: hair n=98 mean0.061 p90 **0.080**; eyes n=3·hood_up n=3·hood_down n=0 → 샘플 부족; paired photo→skin benchmark 없음.
  - **630 passed**. 다음: eye/hood extraction 확대, train-only production pack, 30–50 paired pilot.

- 2026-11-01 (Phase 2 eye-quality gate): eye extractor를 완화하면 holdout coverage가 n=3→93으로 뛰었지만 zero-sclera iris-only template이 대량 생성됐다(품질 악화). 이를 **metric gaming**으로 판정해 완화 extractor를 되돌리고 `reference_qa`에 `quality_ok`/`template_quality` gate를 추가했다. zero-sclera eye를 거부하는 회귀 테스트 추가. **631 passed**. 다음: 수동/seed label 기반 eye template curation, hood_down 보강.

- 2026-11-01 (paired benchmark scaffold): `skinmaker/paired_benchmark.py` + `scripts/check_paired_benchmark.py` + `docs/paired-benchmark.md`. Hand-approved pairs only; unapproved candidates do not count. 10-photo current-output pilot seeded in `out/paired_benchmark` (0 approved, accepted=false — honest). Tests **633 passed**. Next: 30–50 approved pairs and human preference scoring.

- 2026-11-01 (paired review workflow): `scripts/build_pair_review.py`가 [photo | front | back] 10-pair sheet(`out/paired_benchmark/review_sheet.png`)를 생성; `set_approval`/`review_pairs.py`로 human approve/reject. Pilot 10장은 모두 approved=false(현재 출력은 hand-approved ground truth가 아님). **634 passed**.

- 2026-11-01 (deterministic production QA matrix): `skinmaker/production_qa.py` + `scripts/run_production_qa.py` + `docs/production-qa.md`. 49 cases (8 styles × 3 hoods × noise 0/50 + beard full) check validate_image, beard absence (side hair allowed, noise tolerance), both eyes, hood-up isolated-pixel islands, eye-row hood coverage. **636 passed**, matrix ok.

- 2026-11-01 (template review queue): eye/hood candidate gallery(`out/production_benchmark/template_gallery.png`) + `scripts/review_templates.py`/approval manifest. Train-only **19 eye, 1 hood-up, 3 hood-down** candidates; all unapproved. Production pack stays strict/quality-gated. Tests **637 passed**.

- 2026-11-01 (production gate): `skinmaker/production_status.py` + `scripts/production_status.py` aggregate all gates fail-closed. Current status ready=false, blockers: eye/hood holdout n, 0 approved templates, 0 approved paired examples. **639 passed**. Release gate is not wired to CI while human approvals are zero.

- 2026-11-01 (approval→pack integration): `apply_template_approvals` + `build_reference_pack --candidates/--approvals`; only human-approved eye/hood candidates replace pack patterns (none approved yet, so pack unchanged). **640 passed**.

- 2026-11-01 (eye candidate shortlist): train-only 19 eye candidates ranked by objective readability (both eyes, sclera/iris support, adjacency). 6 `recommended=true` **shortlist only**, not approval; gallery/JSON updated. **641 passed**. Gate still blocked on human approvals.

- 2026-11-01 (eye preview): shortlisted eye candidates rendered on a neutral face (`out/production_benchmark/eye_preview.png`) beside mask gallery. Still review-only, 0 approved. **642 passed**.

- 2026-11-01 (user approvals + eye placement): user approved 4 eyes (including 2 zero-sclera anime eyes). Pack rebuilt from approvals; `quality_ok` now allows only explicitly approved zero-sclera templates. All eyes moved to rows **5–6** (one row above chin row7); hooded renders initially selected only non-hood reference eye templates; this was later replaced by weighted all-approved eye selection (c252 ~60%). Beard remains undrawn. **645 passed**.

- 2026-11-01 (eye frequency): all approved eyes eligible for hooded/non-hooded; weighted eye selection `assets/eye_weights.json` makes **c252 ~60%**, 463 20%, 0eb/7de 10% each. This replaces the hood-source filter that left only 463 on hooded renders. Goldens updated, 645 passed.

- 2026-11-01 (L1/L2 bangs policy): current hair shape is still VLM style + SCHP/rule stencil; reference pack supplies tones but not shape. Implemented bounded eyebrow-cover policy: loose bob/long_straight/long_wavy/curly get 5-row fringe covering eyebrow row4 (eyes rows5-6 stay visible), short/pixie stay 3 rows, tied-up ponytail/bun 2 rows. Production QA now enforces loose-vs-exposed policy. **645 passed**. Reference-pixel bang-depth extraction was too noisy; a labeled bang benchmark is needed next.

- 2026-11-01 (L2 hair depth): increased reference column-tone contrast (0.55→0.80, clamp 85–115) and added a connected 1px L2 edge outline at face-opening/silhouette boundaries (colour only, no alpha holes). Hair still covers eyebrow row for loose styles; eyes rows5-6 visible. Goldens updated, **645 passed**.

- 2026-11-01 (limited L2 eye fringe): loose no-hood outputs may now add a 1px L2 fringe over the **top** eye row (row5) for u1/6, seeded ~1/3; bottom eye row6 is always protected. This follows the user allowance for slight L2 eye coverage. Goldens/tests updated; **646 passed**.

- 2026-11-01 (exposure-aware short bangs): short/pixie now become a 5-row eyebrow-covering fringe only when the SCHP/rule front hairline visibly has bangs at rows3-4 center; otherwise they stay 3-row/exposed. Loose and tied-up rules unchanged. **647 passed**.

- 2026-11-01 (reference bang tips): pack now stores the three most frequent reference L2 row4 patterns (dominant `11011011`). Loose 5-row fringes use the selected tip mask as transparent L2 notches, revealing L1 hair (not skin). Goldens updated; **648 passed**.

- 2026-11-01 (bang benchmark): train-only 60-head bang/exposure review sheet (`out/production_benchmark/bang_review_sheet.png`) + label tool. Automatic reference bang classification was too noisy; no renderer policy will be tuned until manual labels exist. **649 passed**.

- 2026-11-01 (fringe profile): replaced the flat fringe block with a per-column profile `(4,5,5,5,5,5,5,4)` for loose/visible bangs; all inner columns cover eyebrow row4, outer corners shorter. Short exposed `(0,3,3,...)`, tied `(0,2,2,...)`. Goldens/tests updated; **650 passed**.

- 2026-11-01 (bang label guard): `label_quality` rejects collapsed label sets; agent labels 19/20 depth5+covered are unusable, so no prior was fitted. **651 passed**. Human/proper labels still required.

- 2026-11-01 (eye reference blocklist + bang labels): five reference sources with 3px/asymmetric pupils (c5e01…, fc8b…, dd3d…, 02ac…, 5d742…) are blocklisted from eye-template extraction only; hair/bang data stays. 60 bang labels are present but the depth distribution is 54/60 at depth5, so `label_quality` still marks them unusable for a prior. **652 passed**.

- 2026-11-01 (long-bang prior accepted): 60 human labels are 90% depth5; guard now allows a dominant style, rejecting only >95% collapse or >20% depth/exposure contradictions. `assets/bang_prior.json` records median5 for long and short. No forced depth-4 variety (only 1/60 reference). **654 passed**.

- 2026-11-01 (reference edge notches): pack stores dominant L2 outer-edge patterns for right/left/back; renderer removes L2 cells only at lower silhouette edges (v>=4), revealing L1 hair. `hairreport` now separates intentional `strand_notches` from defect holes. 60-label long-bang prior accepted (median5). **655 passed**.

- 2026-11-01 (prior-driven depth): `STYLE_BANGS` now loads the long/short median from `assets/bang_prior.json` instead of hardcoding 5. Current median is 5, so goldens are unchanged. SCHP/exposure exceptions still override for short/pixie. **656 passed**.

- 2026-11-01 (interior tone strand): one reference-derived accent column per head face (largest column-tone residual, seeded among top two) is darkened 10% on rows2+ on L2. Colour-only: no alpha holes, no eye/QA changes. Goldens updated; **656 passed**.

- 2026-11-01 (length-specific edge masks): `edge_masks_by_length` stores long/short L2 outer-edge patterns; renderer selects by effective length. Top patterns match the prior aggregate, so goldens are unchanged. **657 passed**.

- 2026-11-01 (hair A/B + highlight): added `scripts/build_hair_ab.py` and read the sheet: center depth5 is right, L2 is mostly solid (no supported interior alpha holes), current is still flatter/darker. Tapered outer corners to `(3,4,5,5,5,5,4,3)` and added one reference-tone dark + light accent column per face. **657 passed**.

- 2026-11-01 (A/B bug + accent): A/B script originally cropped L1 only, hiding L2; fixed composite. Forced one seeded dark accent on flat front/top patterns and strengthened dark/light to 0.85/1.12; loose corners taper to (3,4,5,5,5,5,4,3). Corrected A/B shows L2 highlights/notches; still flatter than refs. 657 tests.

- 2026-11-01 (rejected silhouette clear): clearing stencil front side hair outside the bang profile created bald temple gaps; reverted. Profile remains additive over photo-derived side hair. No code change; 657 tests.

- 2026-11-01 (additive side locks): bob/long loose no-hood fronts get one L2 hair column at u0/u7 rows3-6 when the edge is empty; adds side volume without erasing SCHP hair or touching eyes. Bob golden changed. 657 tests.

- 2026-11-01 (body-drape accents): the reference dark/light accent columns now also apply to long-style body hair (v>=1), not only the head. Head goldens for long/very_long changed; no eye/QA change. 657 tests.

- 2026-11-01 (side/back A/B + flat accents): side/back sheet added; flat reference tone maps on side/back now get one dark + one light accent. Only very_long golden changed; side/back remain dark. 657 tests.

- 2026-11-01 (L2 hair = reference sculpt, branch `feat/hair-l2-masks`, stacked on #34): measured all 537 long/short reference skins. Reference L2 is **sparse**, not a silhouette copy — median L2 coverage top 0.12 / right 0.20 / back 0.38 / front 0.45; no reference face ≥0.95; ~35% of front L2 sits over skin (fringe/temple locks extend past L1); L2 colour = L1 colour underneath (ratio 1.00, fringe ~1.02–1.12). Our solid shell was top 1.00 / sides 0.75–0.98. The earlier "refs are mostly solid" note (A/B entry above) came from front composites only and is wrong.
  - Pack: `hair_masks` = whole-head L2 masks (hair-coloured cells only; bows/clips rejected) → deterministic Hamming k-medoids → per-cluster majority vote; clusters <10 members dropped. Train-only rebuild is otherwise byte-identical. Long 131/45, short 234/19.
  - Renderer: `_template_head_l2` draws the template clipped to photo hair (top/sides/back/bottom only over L1 hair; front over L1 hair, inside style bang depth, or loose-style temple columns; eye rows 5–6 u1–6 never). Same colour as L1 (+4% fringe). Old head code is `_legacy_head_l2` (pack without masks only). Head edge-darkening pass now body-only on the template path. Body drape unchanged.
  - QA: `hairreport` no longer counts uncovered L1 under L2 as a problem; flags `solid L2 shell` (any of top/sides/back ≥90%) instead.
  - After: top 0.12, front 0.16–0.38, sides 0.06–0.12, back 0.12–0.28. A/B: `out/hair_l2_masks/` (`ba3d.png` 3D before/after/ref, `ours.png`, `masks.png`, scripts).
  - Findings for next steps: (1) density-tercile consensus collapses to the same skeleton — the references hold **one** shared L2 shape, not per-style shapes; style differences must come from L1 / body / labelled extras. (2) Reference L1 holds the strand shading (5–7 tones on sides); our L1 is flat → next step. (3) SCHP 8×8 projection gives 1-row forehead and ragged 4–8-row sides vs refs' 3-row L1 front and full sides; consider SCHP for colour/length/bangs only. (4) Body drape L2 is still a solid copy (refs body-back L2 median 0.33).

- 2026-11-01 (L1 hair = reference shading, step 3 on `feat/hair-l2-masks`): reference L1 hair is shaded, not flat — sides/back: sheen band rows 2-3 (+4%) darkening to −12% at row 7 (row variance share 0.47-0.58) plus alternating 1-2px strand columns (±5%); 11-14 colours per face. Artists keep **absolute** spread ~constant (side p10-p90 luma span 14 for near-black hair → 28 for light; relative 0.84 vs 0.13), so ratios would vanish on dark hair (113 refs are near-black).
  - Pack: `hair_l1_tones` = whole-head luma-delta maps (top/front/right/left/back; skins with ≥85% hair sides only), k-medoids, **medoid itself** kept (averaging blurs strands), clusters <10 dropped → 3 maps (177/123/39). `hair_masks` unchanged by the `_kmedoids` refactor.
  - Render: `_hair_tone` adds delta × target(luma)/17 (`L1_TONE_SPAN_DARK/LIGHT`=14/28, `L1_TONE_PACK_SPAN`=17 measured). Rendered weighted span 12.6/17.4/28.8 for dark/mid/light vs refs 14/~20/28. Template L2 uses the same tone as the L1 cell beneath (+4% fringe). Head bottom stays flat.
  - **Policy change:** reference-shaded head hair (L1 hair cells + head L2) is exempt from the block-noise pass — 2-3px noise squares fought the strands and refs have none. Rest of the skin still gets noise; pack-less renders unchanged. The UI "픽셀 질감" help text may need a note.
  - Goldens updated; A/B: `out/hair_l2_masks/s3_flat.png` (2D head, before|after), `s3_3d.png`, `l1deltas.png`.

- 2026-11-01 (L1 hair shape = reference skeleton, step 4 on `feat/hair-l2-masks`): reference L1 hair silhouettes are near-identical (60% majority vote, train-only): back 8 rows for **short and long**; sides full except a front-edge notch — short `right 8,8,8,8,8,5,5,7` (ear), long `8,8,8,8,8,8,8,5`; front depth short `7,5,3,3,3,3,5,7`, long `5,4,3,3,3,3,4,5`. SCHP's 8×8 projection gave 1-row foreheads, 4–8-row staircase sides, and 8-row cheek columns.
  - Pack `hair_l1_shape` {short, long}; `select_l1_shape` buckets by style (ears exposed: short/pixie/ponytail/bun; covered: bob/long_*/curly).
  - `HS.reference_stencil(shape, photo_stencil)`: shape from the pack; from the photo only bald (kept as-is), `body_rows`, bottom footprint, and `bangs_evidence` (SCHP centre rows 3-4, still drives short/pixie 3 vs 5-row fringe). Applied in `render()` after the style is resolved, for SCHP and rule stencils alike. So `hair_source`/`hair_symmetry` UI options no longer change the head silhouette — only evidence. Consider simplifying/removing them.
  - `hairreport` side-jump check now covers u0-u4 only (the front 3 columns carry the reference notch). Hood-up now clears its face opening on L2 (hair L2 had poked through at u1 rows 3-4).
  - **Open bug (not fixed): head bottom UV orientation.** All 456 refs paint bottom row 7 like front row 7 (edges hair, centre skin: 94/36/32/31/31/32/36/94 vs 94/34/31/30/30/32/35/95) and row 0 like the back. Artists check in Minecraft, so in-game bottom v7 = chin. Our three.js viewer maps `ny` with v0 = front (BoxGeometry), and the renderer/hairreport follow it — so we paint hair under the chin in-game. Fix needs renderer + `skinModel.js` + `hairreport` together; verify with one skin in real Minecraft first.
  - 668 passed, production QA 49 ok. A/B: `out/hair_l2_masks/s4_real.png` (photo | step3 | step4 on 5 real SCHP photos), `s4_3d.png`.

- 2026-11-01 (chin fix + reference body drape + UI cleanup, branch `feat/hair-chin-drape-ui`):
  - **Head bottom orientation fixed** (user decision: trust the 456 refs, no in-game test). Minecraft maps bottom faces with v reversed vs top: texture row 7 = chin/front, row 0 = back. `render.bottom_row(v)` converts the stencil's physical rows (v0 = chin) to texture rows at every write; template L2 converts back for clipping; `hairreport` chin = texture rows 4-7, rear = rows 0..rear-1. Viewer `skinModel.js` swaps `ny` UV rows for **all** parts (marker skin verified: row 0 meets the back face). Previous skins had hair under the chin in-game.
  - **Body drape = reference** (user decision: reference length). Long refs (185): back L1 12 rows (u0/u7 11), chest locks u0-1/u6-7 10-11 rows, side faces edge columns only; L2 strand bands back u1 / u3-4 / u6, front u1/u6. Pack `hair_body` {l1_depth, l2_mask (50% vote), tones (body luma-delta medoids, 1 cluster of 102)}. `long_straight`/`long_wavy`/`curly` share it (`HS.REF_DRAPE_STYLES`, `STYLE_DRAPE` (11, 12)); SCHP body evidence no longer changes their length; long_wavy wave shell and body edge-darkening are legacy-only. Body drape hair is exempt from block noise like the head.
  - **Straight vs wavy dropped** (user decision): VLM enum unchanged, rendering identical.
  - **UI**: removed 헤어스타일 표현 / 머리 좌우 모양 controls. Backend still accepts `hair_source`/`hair_symmetry` but ignores them (echoes mask/symmetrized); `hair_overlay` validation unchanged.
  - `hairreport`: drape length measured on L1 (`DRAPE_TOL` 45 for shaded drape); reference-drape styles cap at 12.
  - 670 passed, production QA 49 ok, lint clean, build ok. A/B: `out/hair_l2_masks/drape_3d.png`, `chin_ab.png`, `chin_marker_bottom.png`.

- 2026-11-01 (deepseek 재탐색/작업 브랜치): 사용자 지시("코드를 재탐색하고 앞으로의 작업을 위해 deepseek branch를 열어")로 Claude 세션 이후 상태를 다시 확인하고 `deepseek` 브랜치를 열었다.
  - 기준: `origin/master` = `fc39cf0` (PR #36 머지). 종전 워크트리 `feat/hair-chin-drape-ui`(`084d7b5`)와 `git diff` 0 — 로컬 트리는 이미 master와 내용이 동일했다. `deepseek` 는 `origin/master` 에서 생성했고 업스트림은 `origin/deepseek` 로 둔다.
  - 검증: `.venv/bin/python -m pytest -q` → **670 passed in 245.69s** (2026-11-01 20:52 KST, SCHP 모델 포함). `pytest --collect-only -q` → 670. README/§2 의 657 은 낡은 값이라 670 으로 갱신했고, 과거 세션 기록값은 감사 교훈대로 건드리지 않았다.
  - 구조 재확인: `format.py`(UV 정본) → `colors.py`(WB·군집·마스크 근거) → `attributes`/`classify`(14필드 이중 질의) → `render.py`(reference pack 의 L1 shape/tones + L2 mask + body drape, 이후 hood/noise) → `candidates.py`; 웹은 `backend/app.py` 단일 `POST /api/v1/generate-skin` + `frontend/src/App.jsx`/`Skin3DViewer`/`skinModel.js`. QA 게이트는 `production_qa.py`(49 케이스), `reference_qa.py`(train/holdout), `paired_benchmark.py`, `production_status.py`(fail-closed).
  - 게이트 재실행: `scripts/production_status.py` → `ready=false`. blockers = eye/hood holdout 부족(eyes<20, hood_up<10, hood_down<5) + hood_up 0/2·hood_down 0/1 승인 + paired 0/30. eyes 4개만 승인됨 — 코드 문제가 아니라 **인간 라벨/승인 대기**다.
  - 남은 리스크: `hair_source`/`hair_symmetry` 는 API가 받고 응답에 에코하지만 렌더에는 쓰이지 않는다(하위호환); `pose.py` 는 휴면(mediapipe 제거); 미추적 `docs/pipeline_overview_ko.md` 는 2026-10-29·610 tests 기준이라 현재와 어긋난다(커밋 여부는 사용자 판단).
  - 이번 커밋은 README/handover 문서만 변경하며 코드·에셋은 무변경. 이후 실제 작업은 기존 `feat/*` PR 흐름을 유지한다.

- 2026-11-01 (hood-up + 긴 머리 렌더 수정, `deepseek`): 프로덕션에서 후드 업 + 긴 흑발 사진이 ① 앞 chest lock 이 머리 바로 아래 2행에서 절단되고 ② 뒷머리 드레이프가 후드 위로 노출됐다.
  - 원인: `render_body`/`render_hair_overlay` 가 hood 와 무관하게 reference drape(back 12행, front u0-1/u6-7 11행)를 그리고, `render_hood_overlay` 의 cowl(L2 front/back rows 0-1~2)이 front lock 상단을 덮었다. 후드는 L2, 머리는 L1 이라 옷이 머리 위에 그려진 것.
  - 수정: hood up 에서 `hide_back_drape` — body back 전체 + side face 의 뒤쪽 edge column 만 제거(right u0=뒤·left u0=앞, 앞쪽 edge 는 유지). front lock 은 유지하고 hood cowl 이 `body_hair_cells` 를 덮지 않게 skip (머리는 옷 위로 떨어진다). ponytail tail·long_wavy legacy tail 도 hood up 에서 숨김. hood down 의 front cowl 도 같은 skip 을 적용.
  - 검증: 신규 테스트 2개(hood-up back hair 0 / chest lock row0 / side edge 방향), production QA 49 ok. QA matrix 에 hood-up back-hair·chest-lock gate 를 추가했고, 수정 전 코드에 같은 gate 를 돌려 `ok=False`(`hood-up back hair at (0,0)`)로 회귀를 잡는 것을 확인했다.
  - A/B: `out/hood_bug/compare_3d.png` (before | after, front/back), `before.png` / `after.png`. **672 passed** (241.61s), production QA 49 ok. 코드 변경: `render.py`, `production_qa.py`, `tests/test_render.py`.

- 2026-11-01 (hood-down 참조 cowl, `feat/hood-down-cowl`, #37 위 stack): 후드 다운이 참조 팩의 `hoods.down` 마스크를 선택만 하고 쓰지 않아, 8×3 솔리드 front 밴드가 상의 패턴 상단 3행(스트라이프 등)을 덮었다.
  - 수정: down 경로가 선택된 마스크의 front/back 셀만 그린다. 위쪽 edge 셀은 `top_alt` fold rim, 나머지는 top 10% 어둡게. body hair 셀은 skip (머리는 옷 위). `production_qa` 에 down front L2 ≤8셀 gate 추가 — 수정 전 코드에서 24셀 red 확인.
  - 검증: **673 passed** (240.72s), production QA 49 ok. A/B: `out/hood_bug/down_compare.png` (stripe/plain before|after), `down_3d_zoom.png`.

- 2026-11-01 (결과 미리보기 모달 제거 + 뷰어 고정, `feat/viewer-ui`, #38 위 stack): 사용자 지시 3건 — ① 변환 후 완성 미리보기 창 제거 ② 자동 회전 제거(마우스 전용) ③ 조명 변화 제거(가장 밝은 고정 조명).
  - `SkinPreview.jsx`·`previewOpen` 상태·모달 CSS 삭제. 생성 결과는 기존 `.result-section` 에 즉시 표시되고 "미리보기 다시 열기" 버튼도 제거.
  - `Skin3DViewer`: `useFrame` 자동 회전 제거 → `OrbitControls` 마우스 드래그로만 회전. 조명은 `ambient 1.1` + key `directional 1.8` + fill `0.7` 고정(조명 애니메이션 없음).
  - 검증: `npm run lint` / `npm run build` green. Headless CDP 실측: 실사진 생성 후 `.skin-preview-dialog` 0개·"미리보기 다시 열기" 없음, 뷰어 2.5s 간격 스크린샷 **픽셀 동일**(자동 회전/조명 변화 0), 마우스 드래그 후 diff 발생(수동 회전 정상). 스크린샷 `out/ui_test/`.

- 2026-11-01 (template-variant QA coverage, `feat/qa-templates`): 로드맵 item 4 — 49-case matrix 는 스타일당 시드 1개라 hood up 4종/down 2종/eyes 4종 중 일부만 검증했다.
  - `tests/test_production_qa.py`: 팩의 모든 hood 템플릿을 강제 선택해 noise 0/50%에서 `_check` invariant 검증, 모든 eye 템플릿을 강제해 양안/row6 L2 clear 검증. 템플릿 수(4/2/4)를 pin 해 팩 재빌드 시 리뷰를 강제.
  - 검증: **675 passed** (273.77s). 코드 무변경(테스트만); release gate 의 49-case report 는 그대로.

- 2026-11-01 (deprecated hair params 제거, `fix/hair-params`): `hair_source`/`hair_symmetry` 폼·응답 필드를 제거했다. reference skeleton 도입(2026-11-01) 이후 렌더에 영향이 없던 잔재이며, 내부 `extract` 인자는 유지한다(`tests/test_colors.py` 가 계속 검증). 구클라이언트가 보내도 FastAPI가 무시하고 200; `hair_overlay` 만 응답에 남는다.
  - 검증: **675 passed** (266.03s). backend 계약 테스트 갱신: legacy 필드를 보내도 200·응답에 없음, `hair_overlay` 가비지는 400.

- 2026-11-01 (slim-geometry QA, `feat/slim-qa`): `production_qa` 가 classic 만 검사하던 공백. slim 1케이스(hood up, long hair, noise 0) 추가, `_check(model=)` 로 `validate_image(model)`; 사용하지 않던 `get_layout` 제거. **50 cases**.
  - 검증: 50 cases ok, **675 passed**. 문서(`production-roadmap`, `production-status`, `production-qa`)의 49-case 표기도 50으로 갱신.

- 2026-11-02 (모바일 결과 가시성, `fix/mobile-result-scroll`): 미리보기 모달 제거 후 모바일에서 변환 결과가 화면 밖에 남는 회귀(scrollY=0, result top=919 > viewport 701). 결과 섹션이 뷰포트 아래일 때만 `scrollIntoView`(reduced-motion 존중), 이미 보이면 스크롤하지 않는다.
  - 검증: headless CDP 모바일 창 before `scrollY=0/top=919` → after `scrollY=919/top=0`; `npm run lint`/`build` green.

- 2026-11-02 (파이프라인 개요 갱신, P1-7): `docs/pipeline_overview_ko.md`를 2026-10-29 초안(1df10c7/610 tests)에서 현재 master(226ce53/675 tests) 기준으로 갱신했다. 14필드, reference pack(L1 스켈레톤/음영 톤/L2 마스크/body drape), head bottom row7, 후드 up/down, API 정리(`hair_source`/`hair_symmetry` 제거), 웹 UI(모달 제거·고정 조명·모바일 스크롤), QA 50 cases, 프로덕션 게이트/인게임/스코어링 항목을 반영하고 §8 변경 요약을 추가했다.
  - 검증: 문서 내 stale 수치(610/539/13필드/5필드/8×8 스텐실) 제거, `git diff --cached --check` clean. 문서-only 변경(테스트 수 불변).

- 2026-11-02 (production gate v2 / 라운드 종료, `feat/gate-v2`): D1–D7 결정을 코드·테스트·문서로 고정.
  - D1 eyes holdout-n **면제**(user-accepted, data-limited; approved eyes 4는 유지), D2 hood_down **n≥5 + p90≤0.25**(count-only 통과 금지), D3 hood_up **n≥3**(코퍼스 상한; 10은 데이터 필요), D5 pack v2 **보류**(v1 split/pack 유지), D6 라벨 불일치 3쌍 stratum 제외(pair 보존).
  - D4 활성 팩 리뷰 시트 `out/production_benchmark/pack_review/review_sheet.png`(up 4 / down 2) 작성 — **사람 승인만 남음**.
  - D7 결과: gate v2 `ready=false`; blockers = hood_down n, approved up 0/2, down 0/1. paired **72/30 accepted**. 근거·잔여 리스크는 `docs/production-gate-v2.md`.
  - 검증: **676 passed** (242.20s), `tests/test_production_status.py` 3 (eyes waiver + hood_down p90 gate).

- 2026-11-02 (후드 형상 수정, `fix/hood-shape`): 사용자 피드백 — "모든 hood up이 너무 깊고, 모든 hood down은 목 뒤에 후드가 없다".
  - **up**: `render_hood_overlay` 개구부를 3/4행 → **2행**으로 올리고 brim을 row 1로 내려 이마/앞머리를 노출. 팩 up 템플릿 4개는 front mask가 rows 0-2 full로 동일하고 **렌더에 쓰이지 않는다**(절차적 풀셸) — 템플릿 승인만으로는 모양이 바뀌지 않는다는 사실을 확인.
  - **down**: 기존 참조 cowl 위에 나페 border(옆 1px/뒤 2px, head L2 hair 하단 기준) + body back **1행 fold**(중앙 shadow, hair 위에 그림) 추가.
  - 검증: **677 passed** (361.62s), production QA **50 ok**, A/B `out/hood_ab/hood_ab_sheet.png`. 테스트 갱신: `test_hood_up_opens_at_row_two` 추가, crown/down-cowl 테스트를 새 정책에 맞춤.
  - 주의: 승인된 72쌍은 **v1 기준선**이다. 후드 쌍은 재생성·재승인이 필요하며, 그때까지 게이트는 v1 승인을 유지한다. 팩 리뷰 시트(`out/.../pack_review/v3`)도 이 변경 전 렌더라 재생성 대상.

- 2026-11-02 (최종 head-only 후드 마스크, `fix/hood-shape`): 사용자가 마스크 편집기에서 최종 마스크를 완료 → `assets/hood_masks.json`(up L1/L2, down L2 back/sides, **body 0**).
  - `skinmaker/hood_masks.py`로 공유 렌더러를 만들고, `render_hood_overlay`가 asset이 있으면 마스크 경로를 사용하도록 연결(asset 없으면 레거시 pack fallback).
  - up: L1 front row0 브림 + L2 장식/심/엣지. down: head L2 nape/sides + **body back 1행 fold**, **body front cowl 0**.
  - 검증: **677 passed** (773.21s, 부하로 느림), production QA **50 ok**, A/B `out/hood_ab_masks/hood_ab_masks.png`. 테스트: down mask-path/up brim/crown 갱신, 레거시 variant/fur는 `load_hood_masks` monkeypatch로 fallback 테스트.
  - 주의: 승인된 72쌍은 **pre-mask v1 기준선**이다. 후드 쌍은 재생성·재승인이 필요하며, 그때까지 게이트는 v1 승인을 유지한다. 에디터 도구(`tools/mask_editor/`)는 로컬 untracked이고, 저장 상태는 `out/mask_editor/mask.json`이다.

- 2026-11-02 (head.bottom 마스크 프로덕션 반영, `feat/hood-bottom-masks`): 사용자가 에디터에서 저장한 최종 마스크에 `head.bottom`이 포함됨 — up L1 16 / L2 6, down L2 16 / L1 0. `assets/hood_masks.json` 갱신, `skinmaker/hood_masks.py`의 HEAD_FACES에 bottom 추가 → 프로덕션 렌더가 bottom L1/L2를 적용.
  - 에디터: face 탭과 atlas에 `head.bottom`, 3D `ny` 레이캐스트로 직접 편집(로컬 `tools/mask_editor/`, untracked).
  - 검증: **678 passed** (724.71s), production QA **50 ok**, `test_final_asset_applies_head_bottom_masks`; asset bottom up 16/6, down 16/0.
  - 주의: 72 approved pairs는 **pre-bottom v1** 기준선이다. 후드 쌍은 재생성·재승인이 필요하며, 그때까지 게이트는 v1 승인을 유지한다.

- 2026-11-02 (hood-down long_hair body-back hair 제거, `fix/hood-down-back-hair`): 사용자 요청 — hood_down + long hair에서 몸통 뒷면에 머리카락을 그리지 않는다.
  - `render_body`/`render_hair_overlay`에 `hide_body_back_hair` 추가; `render()`가 `hood == "down" and hair_length == "long"`에서 자동 설정.
  - body **back face만** hair skip (side locks는 유지); long_wavy/ponytail의 body back tail도 skip. editor preview도 같은 플래그 사용.
  - 검증: **679 passed** (729.00s), production QA **50 ok**, hood-down long vs short body back L1/L2 diff **0**; body back L2 = 12 fold, body front L2 = 20 base hair.
  - 주의: 72 approved pairs는 pre-mask v1 기준선이다. 후드 쌍은 재생성·재승인이 필요하다.

- 2026-11-02 (medium hair body-back skip 확장, `fix/body-back-hair-medium`): 프로덕션 E2E에서 VLM이 long-hair 사진을 `hair_length=medium`으로 분류해 body back L2 hair 40셀이 남는 것을 확인. `hide_body_back_hair` 조건을 `long` → `long|medium`으로 확장(short는 원래 없음). 테스트에 medium long_wavy 추가.
  - 검증: **679 passed** (710.36s), QA 50 ok; medium/long/short 모두 body back L2 12(fold), hair 0. 배포 후 프로덕션 E2E 재확인 예정.

- 2026-11-02 (Gate v3, `feat/gate-v3`): 후드가 `assets/hood_masks.json` 마스크 기반으로 바뀐 것에 맞춰 게이트를 재정의.
  - 팩 hood 템플릿 승인(2/1)과 hood holdout coverage blocker 제거(보고만); `assets/hood_masks_approval.json`(SHA+policy)로 마스크 승인.
  - `benchmark_baseline.json`(mask_sha+policy) 없거나 불일치하면 **paired benchmark stale** blocker. 현재 72쌍은 pre-mask v1이라 baseline missing으로 `ready=false`.
  - 현재 blocker는 **1개**: `paired benchmark baseline missing (regenerate/re-approve)`; 나머지(hair/QA/eyes/mask approval/pairs count)는 통과.
  - 문서: `docs/production-gate-v3.md`, `docs/production-status.md`. 테스트 4개.

- 2026-11-02 (지퍼 색, `feat/zipper-color`, notes 30건): `draw_zipper`의 고정 `METAL`을 상의 색 파생으로 변경. 중간/밝은 상의는 0.78 shade, 아주 어두운 상의는 흰색 45% mix로 대비 유지; 단추는 그대로.
  - 검증: **681 passed** (243.78s), QA 50 ok; `test_zipper_color_is_derived_from_top`; A/B `out/zipper_ab/zipper_ab.png`(before silver → after blue-derived).
  - 주의: notes 30건 중 "지퍼 색이 상의/잠바/후드 색을 닮아야"를 직접 해결. 72 approved pairs는 여전히 pre-mask v1이며 paired baseline은 보류 상태다.

- 2026-11-02 (open jacket/inner layer, `feat/open-jacket`, notes 15건): `closure_type`에 **open** 추가(VLM hint/CategoryPanel 라벨 포함). `draw_open_front`가 가운데 2px를 이너(top: inner_top 색)로 채우고 u2/u5에 겉옷 엣지, 지퍼/단추는 그리지 않음. 칼라는 그 뒤에 덮고 넥타이는 유지.
  - 검증: **682 passed** (245.38s), QA 50 ok, frontend lint/build ok; `test_open_jacket_shows_inner_strip_and_no_zipper`; A/B `out/open_jacket_ab/open_jacket_ab.png`(closed zipper → open+gray inner).
  - 주의: VLM이 실제 열린 잠바를 open으로 분류하는지는 실사진 E2E로 확인 필요. 72 approved pairs는 여전히 pre-mask v1/paired baseline 보류.

- 2026-11-02 (무늬 연속성, `feat/arm-patterns`, notes 6건): `render_arms`가 “무늬는 소매에 넣지 않는다”고 단색 처리하던 것을 변경. stripe/check/plaid는 `_pattern_color`, graphic은 크롭 texture를 소매에도 적용; 소매 끝 seam은 유지.
  - 검증: **683 passed** (243.85s), QA 50 ok; `test_arms_use_the_body_pattern`; A/B `out/arms_pattern_ab/arms_pattern_ab.png`(plain arms → striped arms).
  - 주의: 의상 색 재현(9건)은 색 샘플링/폴백 문제로 분리해 별도 진단이 필요하다. 72 approved pairs는 여전히 pre-mask v1/paired baseline 보류.

- 2026-11-02 (color audit + outer guard, `fix/color-outer-guard`): 수기 notes 의상 색 9건 audit. pair 사진에서 `quality.inspect`→`colors.extract`로 observed top/outer/inner를 실측.
  - Root cause: 어두운 outer 표본(그림자/바지)이 확신 있는 top을 덮어씀(teal/gray→black); hoodie는 outer 후보에서 빠져 배경 오염 top(beige→light blue) 사용.
  - Fix: layered(inner_top≠none)에서 inner가 dark/missing이고 top이 40 luma 이상 밝으면 outer 무시; hoodie를 outer 후보에 추가. 단일 재킷(inner none)의 outer 우선은 유지.
  - 검증: teal `(27,26,27)→(73,139,164)`, gray `(37,36,44)→(166,187,192)`, beige `(198,224,250)→(142,122,99)`; **686 passed** (241.29s), QA 50; A/B `out/color_audit/color_audit_ab.png`; 문서 `docs/color-audit-2026-11-02.md`.
  - 남은 색: pink/white top(배경 오염), 흰 바지(bottom), 금발(hair low-confidence/dark). 후드 형상/머리색 테마는 아직.

- 2026-11-02 (hair fallback, `fix/hair-fallback`, notes 5건 중 2건 개선): top background reject 실험은 악화(pink→MISSING, white→brown, teal→red)되어 폐기. `resolve_colors`의 hair fallback을 조정 — low-confidence라도 luma>90인 밝은 샘플은 측정색 유지, 어두운 샘플은 default.
  - 검증: gold `#ddc19c` → blond; `#8d6648` → brown(개선); **687 passed**, QA 50; A/B `out/color_audit/hair_audit_ab.png`; 문서 갱신.
  - 남은 색: pink/white top(region), white pants(bottom), dark gold hair(00/02/06); 후드 형상 6건.

- 2026-11-02 (WB cap, `fix/wb-cap`): 공격적 skin-anchored WB gain(R 0.80~0.87/B 1.14~1.15)이 white/beige를 light blue로 만드는 것을 확인. `WB_CLIP` 1.25→**1.10**, 10% 초과 gain은 미적용(identity). white hood 2건 + beige 개선; teal/gray는 outer guard 유지.
  - 검증: **687 passed**, QA 50; A/B `out/color_audit/wb_ab.png`; 남은 pink/pants/dark hair/hood geometry.

- 2026-11-02 (SCHP upper-clothes top, `fix/seg-top-color`): WB_CLIP 1.10 유지(1.05는 lipstick WB confidence 테스트를 깨서 폐기). `extract`가 SCHP Upper-clothes(4) 마스크에서 **raw RGB** top 색을 뽑도록 override; bands는 small mask fallback. pink `#e4cbc7`, white hood near-white, beige 개선.
  - 검증: **687 passed** (240.34s), QA 50; A/B `out/color_audit/seg_ab.png`; 남은 white pants(bottom)/dark hair/hood geometry.

- 2026-11-02 (white pants bright mask, `fix/seg-bottom`): SCHP Pants/Skirt 마스크 bright 60%에서 bottom 샘플. white pants `#c18a69`→`#e9e2de`; trusted seg bottom은 white-as-background fallback을 우회하고 `bottom_plausible=True`.
  - 검증: colors 90 passed, full suite/QA; A/B `out/color_audit/pants_ab.png`; hair는 VLM bbox/light percentile로도 dark(region 자체 dark), hood geometry 미착수.

- 2026-11-02 (hood audit, `docs/hood-audit`): 후드 형상 6건을 최종 마스크 기준으로 감사. 03(앞머리)/17(밖 머리)/05(깊은 후드)는 마스크로 해결, 07/11(후드 안 모자)은 headwear 스키마·색 샘플 부재, 09(얕은 후드/귀)는 depth/귀 속성 부재. A/B `out/hood_audit/hood_audit_1.png`, `_2.png`; 문서 `docs/hood-audit-2026-11-02.md`. 코드 변경 없음.

- 2026-11-02 (headwear, `feat/headwear`): `headwear`(none/beanie/cap) 속성 + VLM hint + CategoryPanel 라벨. 후드 up일 때 head front row1에 1px 챙; cap은 light, beanie는 dark heuristic (색 샘플 없음). VLM E2E: `hood_up_short_hair_11` → headwear=beanie; `07`은 beanie로 오분류(원본 white cap, UI에서 cap 수정 가능). A/B `out/hood_audit/headwear_ab.png`.
  - 검증: full suite/QA; 남은 후드 09(귀/depth), dark gold hair.

- 2026-11-02 (hood_fit/ears, `feat/hood-fit`): `hood_fit`(normal/shallow/deep) + UI. 후드 up + shallow이면 hood overlay 뒤 side-front(u6/u1, v4-5)에 skin shade 귀 2px. VLM E2E 09는 `hood_fit=normal`(자동 감지 실패; UI에서 shallow 수정). A/B `out/hood_audit/ears_ab.png`. 후드 6건은 마스크/headwear/hood_fit으로 모두 처리(09는 수동 설정).
  - 남은 골: dark gold hair 3건.

- 2026-11-02 (hair audit, `docs/hair-audit`): dark hair 3건(00/02/06)은 source-limited. SCHP mask dark(#3e1a0c/#191615/#1f1c1a), VLM bbox-only도 dark/empty, bright clustering에도 gold 없음. 02 blonde는 뒤에 있는 다른 사람; 00/06은 auburn/brown. 수동 hair color override 또는 머리가 보이는 사진이 필요. 크롭 `out/hair_audit_crops.png`; 문서 `docs/color-audit-2026-11-02.md`.

- 2026-11-02 (manual hair colour override, `feat/hair-override`): API `hair_color`(#rrggbb) + 메인 설정 패널 color input/checkbox. source-limited 3건(00/02/06)을 사용자가 gold로 지정 가능. API E2E `#d4af37` → gold hair; A/B `out/hair_override_ab.png`.
  - 검증: backend 35, full suite/QA; invalid color 400 `bad_hair_color`; mask editor는 색 피커 없음 유지(메인 패널만).

- 2026-11-02 (attribute masks Phase 1a, `feat/attribute-masks`): 일반 `assets/attribute_masks.json`(+approval) 도입, hood.up/down 마이그레이션, headwear.cap/beanie + hood_fit.shallow seed. `render()` `mask_override`; production은 approved asset, 없으면 procedural. 에디터 key/value tree(hood/headwear/hood_fit) + general `/api/defaults|preview|save`; gate가 general asset SHA를 읽음.
  - 남은 Phase 1b+: hair/beard/body/arms/legs, 3D all-part pick/atlas, seed exporter, approval CLI, docs.

- 2026-11-02 (head masks Phase 1b, `feat/head-masks`): editor keys hair_style/hair_length/beard + `apply_head_masks` post-pass. Hair L1 clip/add + L2 clip; style/length intersect; beard adds hair-shaded front cells; preview uses hood=none for hair/beard. Blank masks by default; seed/all-part 3D remain.
  - 검증: 702 passed; QA 50; custom hair/beard mask tests; editor defaults expanded; assets/approval unchanged.

- 2026-11-02 (hair seed, `feat/head-mask-seed`): editor `/api/defaults`가 hair_style/hair_length 마스크를 procedural head hair cells로 seed(L1; L2는 L1 fallback). `render_head(return_cells=True)` 추가. bob/long = 272 cells, short = 156; beard는 procedural 부재로 blank.
  - 검증: editor defaults test hair cells>0, beard=0; full suite/QA.

- 2026-11-02 (all-part editor + sleeve, `feat/all-part-sleeve`): editor PARTS 6 / FACES 36 / real dims; viewer `pick(part,layer)` for body/arms/legs; part tabs + dynamic atlas grid; `sleeve_len` masks seed + `render_arms` clip. Tests 703; QA 50; asset/approval unchanged.

- 2026-11-02 (bottom masks, `feat/bottom-masks`): all-part editor + `bottom_garment` (jeans/shorts/skirt/pants/none). `render_legs` 후 apply_bottom_masks가 rows0-8 clip (shoes rows9-11 유지); editor는 bottom=none 대비 diff seed (352 cells). Tests 704; QA 50; asset/approval unchanged.

- 2026-11-02 (structure masks, `feat/structure-masks`): editor keys closure_type/collar_type/pocket_type/neckwear; structure drawers + tie accept body.front mask; seeds 11/16/2/6/2 cells. Tests 705; QA 50; asset/approval unchanged.

- 2026-11-02 (inner_top + approval CLI, `feat/inner-approval`): inner_top mask (body throat + arm cuffs, 38-cell seed); scripts/approve_attribute_masks.py validates draft -> asset + SHA approval (requires --yes). Tests 708; QA 50; production asset unchanged until run.

- 2026-11-02 (top_garment, `feat/top-garment`): body/arm/leg(0-8) mask, seed tee/vest 550, dress 582; editor 14 keys/56 entries. Tests 709; QA 50. All 14 shape keys done; approval CLI promotes drafts; paired deferred.

- 2026-11-03 (editor boot fix, `fix/editor-boot`): viewer.js `PART_UV2`가 `HEAD2` 정의 전에 평가돼 TDZ ReferenceError → 모듈이 부팅 전에 죽고 `/api/defaults` 요청 없음/“불러오는 중” 고정. 정의 후로 이동; index에 error/unhandledrejection status handler; app.js v10; 초기 face `front`. Headless Chrome에서 defaults 200 → preview 200 → status `head / hood.up / L1 / head.front` 확인.

- 2026-11-03 (body hair masks, `fix/body-hair-masks`): hair mask seed에 body L1/L2 drape 포함(long_wavy 예: L1 186, L2 50); `apply_body_hair_masks`가 L1/L2 body hair를 mask로 clip/add; hood-down back policy 유지. 3D Mask view/body atlas에 body hair 표시. Tests 710; QA 50.

- 2026-11-03 (head L2 hair, `fix/head-l2-hair`): head L2 mask seed from overlay-on vs hair_overlay=False baseline (long_wavy head L2 72 cells); apply_head_masks L2 clip; Mask view/head L2 atlas editable. Tests 711; QA 50.

- 2026-11-03 (hair_length preview style, `fix/hair-length-preview`): preview/seed base style mapping short→short, medium→bob, long/very_long→long_straight. head L1 146/212/272/328, body 0/0/186/186; short no longer looks like long_straight. Tests 712; QA 50.

- 2026-11-03 (hair_length saved migration, `fix/hair-length-draft`): stored draft hair_length body faces replaced by new length-matched seed (head edits preserved): short/medium body0, long/very_long 186 L1. Fixes short showing very_long-like saved body drape. Tests 712; QA 50.

- 2026-11-03 (seed reset + hair_style base, `fix/editor-seed-reset`): saved drafts override new seeds -> `/api/seed` + "Seed로 되돌리기" per key/value; hair_style seed/preview base very_long so hair_length=very_long is not clipped by long-baseline style masks. Tests 714; QA 50.

- 2026-11-03 (QA contact sheets, `feat/qa-contact-sheet`): `run_production_qa.py` now writes a labelled contact sheet (`--image`, default `out/production_qa/contact_sheet.png`; `--asset` to QA a draft). Production asset c4bae: 50/50 PASS. Promoted draft b387: 17 FAIL, all hood-up + long hair body-back; stay undeployed. Tests 715.

- 2026-11-03 (combo preview P0, `feat/combo-preview`): `/api/defaults` 16-key enums/defaults/models/combo; `/api/preview` combo/model/effective/warnings; editor 16-select combo panel, mask key/value auto-sync, URL+localStorage; classic/slim 2D; 3D classic front; symmetry metadata note. Tests 719; QA 50. P1: slim 3D, presets, 3D back/overlay; production site out.

- 2026-11-03 (P1 slim 3D + presets + 3D capture): viewer.js slim arm 3px UV/geometry + `setModel`; editor model select drives 3D (classic/slim); combo presets (hoodie/jacket/dress/tee); 3D headless capture fixed with `--use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader`; QA 3D page renders 16 of 17 contexts (WebGL limit). Tests 719; P2 production site out.

- 2026-11-03 (L1/L2 multi-select, `feat/layer-multiselect`): layer tabs toggle independently (at least one); atlas renders every selected layer (2 grids/face); one paint stroke applies to all selected layers (mirror too); 3D `setEditableLayer` accepts an array and shows the L2 shell when selected; status `L1+L2`. CDP verified: layers ["L1","L2"], atlas 72, one paint sets L1=1/L2=1. Tests 719.

- 2026-11-03 (pants erased fix, `fix/top-leg-blank`): `apply_top_leg_masks` treated a blank top_garment leg grid (editor defaults for hoodie) as "remove leg"; it ran after `apply_bottom_masks` and repainted rows 0-8 with skin. Now blank top-leg masks are skipped; dress masks with cells still apply. Regression test added: blank top-leg + jeans bottom keeps the pants. Tests 720.

- 2026-11-03 (top body + hood-up hair migration, `fix/top-hair-mask-migration`): `/api/defaults` now refills top_garment body faces as full (body.back 96/96; body 352) and zeroes hair_style/hair_length body.back (L1/L2) for the hood-up/down policy. QA with the fixed asset: 50/50 PASS. Migration skip top_garment.none. Tests 721.

- 2026-11-03 (person auto-crop, `feat/person-autocrop`): YOLOv8n ONNX exported (13MB) and `skinmaker/person.py` detects the largest person via cv2.dnn (class 0, NMS), 10% margin. `quality.inspect` EXIF transpose → person crop → multiscale face; `PhotoInput.source=person`; backend `crop` form + `no_face` can_crop/image_size; frontend CropModal. Provided fullbody/snow fixture: person (557,245,708,1945), face found, source=person. Tests 690.

- 2026-11-03 (request cancellation, `feat/request-cancel`): `generate_skin` stages now run via `asyncio.to_thread` (`_await_or_cancel`); client disconnect raises 499 between stages; frontend uses `AbortController` and aborts on unmount/beforeunload. Tests 725.

- 2026-11-03 (loading progress, `feat/loading-progress`): loading overlay now shows a progress bar plus a short current-operation line (사진 읽기 → 인물 찾기 → 전신 크롭 → 얼굴 → 의상 분석 → 색 추출 → 스킨 그리기 → 마무리), elapsed-time estimate capped at 92%. Frontend-only; real server progress is a follow-up.

- 2026-11-03 (SSE progress + timings, `feat/sse-progress`): `POST /api/v1/generate-skin` with `Accept: text/event-stream` returns SSE progress (`inspect`/`classify`/`segment`/`extract`/`render`/`steps`/`done`) then a `result` event with `data.timings`; JSON clients unchanged. Frontend parses SSE and drives the loading bar + stage text. Tests 726.

- 2026-11-03 (parallel VLM, `perf/parallel-vlm`): `classify()` now runs the natural-order and reversed-order Gemini calls concurrently (`ThreadPoolExecutor(max_workers=2)`) instead of sequentially, halving the worst-case 2x30s latency; merge/agreement semantics unchanged. Tests 726.

- 2026-11-03 (segment cache, `perf/segment-cache`): `parsing.bottom_mask` caches the SCHP result by RGB pixel SHA-1 in a small 8-entry in-memory LRU (no disk persistence). Same image: ~3.1s → ~0.03s. Tests 726 (118.78s).

- 2026-11-03 (VLM timeout, `fix/vlm-timeout`): `make_transport` now passes `timeout=SKINMAKER_VLM_TIMEOUT` (default **10s**, previously 30s) so a slow Gemini call costs at most 10s instead of 30s. Tests 726.

- 2026-11-03 (final stage order, `fix/final-stage-order`): SSE now emits `saving` (88%) before writing the input/steps/candidate files, then `steps` (95%) after the writes, then `done` (100%). Avoids the bar appearing frozen at the end. Tests 726.

- 2026-11-04 (merge coerced fields + upload suffix, `fix/merge-coerced-upload-suffix`): 코드 리뷰 2건 수정.
  - `classify._merge`: 병합된 `coerced` 에 필드명이 아니라 튜플이 들어가 `"bottom_garment" in attrs.coerced` 가 거짓이었다. 그래서 강제된 필드를 확신 있는 값으로 취급해 S1 커버 폴백(`resolve_sleeve`/`resolve_bottom_ex`)과 패턴 보수화(`effective_pattern`)가 건너뛰어졌다. 이제 필드명을 `append` 한다. 테스트 `test_classify_merge_records_coerced_field_names_flat`.
  - 업로드 저장 확장자: 파일명(`Path(file.filename).suffix`)을 그대로 써서 `x.html` 로 올리면 공개 출처의 `/static/skins/` 에서 `text/html` 로 서빙될 수 있었다. 이제 PIL 이 감지한 형식(JPEG/PNG/WEBP/AVIF → .jpg/.png/.webp/.avif), 그 밖은 `.bin`. 테스트 `test_upload_is_stored_with_extension_from_image_format`.
  - 검증: 신규 테스트 2개 수정 전 실패 → 수정 후 통과; `pytest -q` → **728 passed** (124.04s), exit 0.
  - 미결정: 마스크 승인 정책. `render()` 는 `attribute_masks_approval.json` 의 SHA 를 확인하지 않고 `assets/attribute_masks.json` 을 그대로 쓴다. 승인 검사는 `production_status.py` 게이트에만 있다. 렌더 경로에서 강제할지, 문서만 고칠지 사용자 결정이 필요하다.
  - 로컬 미추적 파일(`assets/yolov8n.pt`, `scripts/build_pack_review.py`)은 이 PR 에 포함하지 않았다.
- 2026-11-04 (UX results, `feat/ux-results`, stacked on `feat/ux-upload-flow`): 결과 영역에 `이 스킨들은 ☰ 스킨 목록에도 저장돼요` 안내 추가. ☰ 스킨 목록 버튼에 저장 개수 배지와 aria-label. 카테고리 JSON 은 이미 `<details>` 로 접혀 있어 그대로 둠. 후보 카드의 `스킨 편집` 버튼은 사용자 결정으로 계속 제거 상태 (나중에 복원 여부 결정).
- 2026-11-04 (UX upload flow, `feat/ux-upload-flow`, stacked on `feat/ux-alerts`): 변환 버튼은 사진이 없으면 비활성 + `먼저 사진을 선택해 주세요.` 안내. 카메라 버튼은 아웃라인(보조) 스타일. 선택한 사진 미리보기에 `사진 바꾸기` / `지우기`. 설정 섹션은 `<details>` 로 기본 접힘. 드래그앤드롭은 이번 PR 에서 만들지 않음 (사용자 결정). 헤드리스 Chrome 에서 데스크톱 1400px / 모바일 360px 확인, 가로 스크롤 없음.
- 2026-11-04 (UX alerts, `feat/ux-alerts`, stacked on `feat/ux-a11y-basics`): `alert()` 2곳을 인라인 안내(`role=status`)로 교체 — 사진 없음(업로드 영역), 삭제 대상 없음(사이드바). 잘못된 파일 형식은 전체 화면 오버레이 대신 업로드 영역 인라인 `role=alert`. 서버 오류 오버레이에 `닫기` / `다시 시도` 버튼 추가 (`다시 시도` 는 같은 사진으로 `handleGenerate()` 재호출). 헤드리스 Chrome 에서 alert 다이얼로그 0건, 재시도 요청 동작 확인.
- 2026-11-04 (UX/a11y basics, `feat/ux-a11y-basics`): `<html lang="ko">`, 한국어 `<title>`/description/theme-color. 편집 창·크롭 모달·파일/서버 오류 오버레이에 `role=dialog|alertdialog`, `aria-modal`, 열릴 때 포커스 이동, Escape 닫기, 닫힐 때 포커스 복귀 (`frontend/src/useDialog.js`). 닫기 버튼 `aria-label`. 대비 부족 `#94a3b8` → `#64748b` (닫기 버튼, `.config-row small`; 흰 배경 2.5:1 → 4.5:1 이상). 헤드리스 Chrome 에서 Escape 닫기 확인.
- 2026-11-04 (remove original card, `feat/remove-original-card`): 결과 영역의 `원본 사진` 카드와 `원본 사진을 왼쪽에 두고…` 안내 문구를 삭제했다 (`inputPhoto` state 포함). 업로드 영역의 `선택한 사진` 미리보기는 유지. 백엔드 응답의 `data.input` 과 `input_*.jpg` 저장은 그대로 두었으며 프론트에서 더 이상 쓰지 않는다. 데스크톱 1400px / 모바일 360px 에서 콘솔 에러·가로 스크롤 없음 확인.
- 2026-11-04 (mask-approval policy decided, `docs/mask-approval-policy`): 사용자 결정 **Option B** — 렌더러는 `assets/attribute_masks.json` 을 있는 그대로 사용한다. SHA 승인(`attribute_masks_approval.json`)은 `production_status` 릴리스 리포트에서만 확인하며 렌더링을 막지 않는다. 코드 동작은 변경 없음; `attribute_masks.py` 독스트링을 정책에 맞게 고쳤다. 승인 검사를 렌더에 강제하려면 별도 결정이 필요하다.

- 2026-11-04 (mask editor fixes, `fix/mask-editor-arm-and-draft-migration`): 두 버그 수정.
  - Slim 3D: `setModel` 이 L2 팔(`arm2`/`larm2`)의 x 를 갱신하지 않아 L1 과 동심이 아니었다. 이제 L1/L2 가 같은 x 를 쓴다.
  - 드래프트: `/api/defaults` 가 저장된 `top_garment`/`hair_length` 드래프트의 body 면을 매 읽기마다 재시드해 사용자 편집이 사라졌다. 저장 파일에 `schema: 2` 마커를 쓰고, 마이그레이션은 마커 없는 레거시 드래프트와 승인 자산에만 적용한다. 훅 정책(후드 up/down 에서 body.back 머리 0)은 그대로 매번 적용.
  - 검증: `tests/test_mask_editor.py` 16 passed (신규 6: 사용자 편집 유지 2, 레거시 마이그레이션 유지, 훅 정책 유지, save 마커, viewer 정적 검사); `pytest -q` → **734 passed** (127.24s); `node --check viewer.js` ok. 렌더 경로 무변경.
- 2026-11-04 (mask editor 2D atlas, `feat/mask-editor-atlas`): 2D 편집기를 캔버스 atlas 로 재설계.
  - 64×64 실제 classic atlas 를 그리고(`/api/defaults` → `atlas.rects`), 마스크 픽셀은 L1 `\` 파랑 / L2 `/` 주황 사선으로 표시.
  - 마스크가 있는 면은 밝게, 없는 면은 흐리게; 빈 면에 칠하면 즉시 밝아짐. 클릭/드래그 칠하기, Shift 지우개, Ctrl+휠·버튼 줌(2–24×).
  - 3D: 어느 파트든 클릭 칠하기(`pickAny`), 편집은 클라이언트 틴트로 즉시 반영되고 서버 렌더가 도착하면 정확한 결과로 교체.
  - 검증: `tests/test_mask_editor.py` 17 + `tests/test_mask_editor_atlas.py`(node 6 tests); headless Chrome CDP 실측: 칠하기 4셀 정확, 면 지우기 0, Shift 지우기 0, L2 클릭 레이어 판별, Ctrl+휠 줌, 3D pickAny body 히트, 콘솔 에러 0. 스크린샷 `/tmp/mecheck/shots/03_zoomed.png`(세션 로컬).
- 2026-11-04 (mask editor history/base/reset, `feat/mask-editor-atlas`): 편집기 추가 기능.
  - Base skin 토글(기본 ON): atlas 배경에 실제 최종 렌더를 표시. 편집 후 서버 렌더가 도착하면 교체.
  - Undo/Redo: 칠하기·채우기·지우기는 셀 단위 diff, seed/reset 은 스냅샷. 100 단계 제한. Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z.
  - 초기 상태로(Reset): `GET /api/seed-all` 의 절차적 seed 로 모든 마스크를 되돌림. 조합 설정은 유지, 디스크는 저장 전까지 불변, undo 가능.
  - 휠 줌(커서 기준 앵커), 우클릭 드래그 지우기.
  - 레이아웃: 보기/확대/도구/기록 그룹 툴바, 사이드바는 조합·key/value·현재 면·파일.
  - 검증: `tests/test_mask_editor.py` 19 + atlas node 6; headless Chrome CDP 21/21 (칠하기·undo·redo·우클릭 지우기·reset=seed·combo 유지·base 토글/갱신·휠 줌 앵커·콘솔 에러 0). 스크린샷 `/tmp/mecheck/shots/10_new_ui.png`.
- 2026-11-04 (mask editor goal, `feat/mask-editor-atlas`): 편집기 문제/버그 수정.
  - 머리 마스크 seed 를 렌더 파이프라인(reference silhouette)에서 가져오도록 변경. rule stencil seed 가 style∩length 교집합에서 옆머리를 잘랐다 (short: 옆면 48/64 맨살 → 7/64, procedural 과 일치).
  - `apply_head_masks`: 파이프라인이 이미 칠한 머리 셀은 strand 음영 유지 (추가된 셀만 평색).
  - Reset/단일 값 seed/draft 기본값이 `_finalize_seed` 를 공유 → 상의 body 재충전 (등판 맨살 94/96 → 0).
  - 미리보기 source: draft(기본) / production(승인 asset). 편집기 UI 에 Draft/Production 토글.
  - 편집기 전용 경고: 모순된 머리 조합 (짧은 스타일 + 긴 길이, 긴 스타일 + 짧은 길이).
  - 뷰어 `dispose()` 로 루프/리스너/GPU 해제.
  - draft schema 3: 첫 로드 시 옛 draft 를 `attribute_masks.pre-v3-<stamp>.json` 으로 백업하고 머리 키를 재시드, 레거시 상의 body 재충전. 이후 로드는 무변경. 편집기 테스트는 임시 OUT 사용(실제 draft 미접촉).
  - slim 전용 마스크: 팔 면(front/back/top/bottom, 3폭)에 엔트리별 `slim` sub-dict. `resolve_model` 은 slim 렌더에서만 적용. 편집기 모델 선택이 atlas 를 slim 레이아웃으로 전환.
  - 사진 기반 seed: `POST/GET/DELETE /api/photo` — 사진의 색·SCHP 머리 실루엣으로 seed 와 미리보기. 초기 상태로/이 값만 seed로 가 사진 기준으로 재시드(undo 가능). 프로세스 전역 상태.
  - 편집기 combo 'Reset' 버튼이 3D 모델과 atlas 를 갱신하지 않던 버그 수정.
  - 사진 속성: 업로드 시 production VLM classify 실행 → 속성이 seed 기준(`_seed_base`)이 됨. 실패는 503/502, 저장 안 함. 편집기가 저장소 `.env` 를 로드(백엔드와 동일).
  - 사진 원본은 저장하지 않음(임시 파일 후 삭제; `/out` 정적 마운트로 노출되던 문제 수정), 미리보기 조합도 사진 속성을 따름(해제 시 기본값).
  - 공유 편집기 접근 토큰: `SKINMAKER_EDITOR_TOKEN` 설정 시 `/api/*`·`/out/*` 에 토큰 필요(헤더 또는 `POST /api/auth` 쿠키). 토큰 파일 `out/mask_editor/access_token`(600, gitignore). 10483 은 토큰으로 기동. 테일넷 URL 에서 curl(401/200)과 CDP 7/7 (토큰 프롬프트→부팅→사진 업로드→조합 반영→/out/photo 404).
  - 검증: `pytest -q` → **756 passed** (사진 비저장 + 토큰 게이트 테스트 추가); 사후 브라우저 CDP 10/10 (업로드→조합 반영·URL 해시·base 재렌더·/out/photo 404·해제 시 기본 조합, 콘솔 에러 0); 실제 Gemini 분류 확인(messi5: shirt/shorts, hair medium·short); headless Chrome CDP 9/9 (slim 전환 4폭→3폭, slim 칠하기는 slim 격자만, undo, classic 복귀, 파일 입력으로 사진 업로드, 콘솔 에러 0). (수정 후, 편집기 테스트 24); headless Chrome CDP 21/21 + Draft/Production 토글 확인; 스크린샷 `/tmp/mecheck/shots/11_after_fix.png`.
## Skin jobs and owner-only edits (feat/skin-owner-edit)

- Generation writes a private job (`backend/private/jobs/<id>.json`): observed colours and
  hair stencil, each candidate's attributes and noise seed, model, noise level, and the
  owner's cookie hash. Fabric-texture images are stored as PNG inside the record.
- Owner cookie `skinmaker_owner`: random per-browser secret, HttpOnly, SameSite=Strict,
  one year. Only its SHA-256 is stored. Only that browser can read or edit the job.
- Input photos are private (`backend/private/inputs/`), served at
  `/api/v1/jobs/<id>/input` to the owner. Previously they were public under /static and
  never deleted by retention (retention only matched `*.png`).
- Owner endpoints: `GET /api/v1/jobs/<id>`, `GET|PUT /api/v1/jobs/<id>/overlay` (mask edits
  on top of the production masks, entry by entry; never touches the shared assets),
  `POST /api/v1/jobs/<id>/render` (rate-limited; writes `<id>_e<rev>_c<n>.png`).
- Empty-overlay re-render is byte-identical to the original output (tested).
- Retention now also removes private inputs and job records older than
  `SKINMAKER_RETENTION_DAYS`, and old public `input_*` photos.
- Not done: the website's edit button and the job-scoped editor UI. That needs job-context
  seeding (the editor's seed functions read the global photo state today) and a job editor
  page in the website.
- Tests: `tests/test_job_codec.py`, `tests/test_jobs.py`, `tests/test_skin_jobs_api.py`;
  backend input tests updated. Full suite: 742 passed.

## Per-skin editor on the website (stacked on feat/mask-editor-atlas)

- Shared seeds: `skinmaker/attribute_seeds.py` (procedural masks from a `SeedContext`:
  observed colours + base attributes). The developer editor and the job editor both use it.
- Baseline for a job: production entries where they exist, else the job's own procedural seed
  (cached per job and candidate, ~0.6 s to compute).
- Overlay: the save stores only entries that differ from the baseline. Preview renders the same
  way as the final render (the editor's masks are turned into that overlay first), so what you
  see is what you get.
- Endpoints (owner cookie required): `GET /api/v1/jobs/{id}/editor?index&baseline` (the payload
  the editor reads), `GET /api/v1/jobs/{id}/seed?key&value`, `POST /api/v1/jobs/{id}/preview`
  (PNG as a data URL, nothing stored), `PUT /api/v1/jobs/{id}/overlay` (diff-based save),
  `POST /api/v1/jobs/{id}/render` (writes `<id>_e<rev>_c<n>.png`).
- Editor page: `GET /edit/{id}` serves `tools/mask_editor/index.html` with job mode injected
  (combo and photo panels hidden, endpoints mapped). Assets come only from
  `/edit/lib/{app.js,viewer.js,atlas.js,vendor/*}`.
- Website: result cards carry `jobId` when the browser owns the job; the edit buttons open
  `/edit/<id>` in a new tab, and fall back to the preview modal otherwise.
- Checks: `tests/test_skin_jobs_api.py` (12, including page ownership and asset allowlist);
  headless Chrome against the local website backend (mock transport): 12/12 (boot, job mode,
  panels hidden, paint +4 cells, instant 3D overlay, save, render new skin served 200,
  painted cells persist after reload, no errors). `npm run lint` exit 0, `npm run build` ok.
  Full suite: 776 passed.
- Not browser-tested: the main page's edit button itself (the new-tab hand-off is by code).
- Deployment order: merge `feat/mask-editor-atlas` first, then this branch. The editor files
  must exist on the host (`tools/mask_editor/`).
- 2026-11-04 (per-skin cap, `feat/skin-owner-edit`): 모자(cap)를 이 스킨에만 켜고 끌 수 있음.
  - 초안 캡 마스크: `assets/headwear_cap.draft.json` (152 texels; 크라운 + 이마 4행 + 옆/뒤 밴드). 프로덕션 자산에는 넣지 않음. 기존 프로덕션 cap 은 이마 1px 브림(8 texels).
  - 원인: 머리카락이 모자 뒤에 그려져 초안의 152 texels 중 32 만 남음. `render(hat_on_top=True)` 가 마스크 모자 셀을 머리카락·피부 위에 마지막으로 칠함. 기본값 False 라 프로덕션 출력 불변.
  - 작업 skin 단위: `POST /api/v1/jobs/{id}/attributes {headwear: none|cap}` (소유자). cap 선택 시 초안이 그 스킨의 오버레이에 들어감. 사용자가 이미 모자 마스크를 가졌다면 덮지 않음. 원본 생성물의 재렌더는 바이트 동일(테스트).
  - 편집기: 툴바 "모자 (cap)" 체크박스 → 저장 후 새로고침. 브라우저 CDP 5/5 + 스크린샷 `/tmp/mecheck/shots/13_cap_on.png`.
  - 검증: `tests/test_hat_on_top.py` 2, `tests/test_skin_jobs_api.py` 14, `tests/test_jobs.py`.
  - 미결: beanie 초안 없음(선택지에서 제외), 모자 색은 고정 #e9eef3, 머리 길이별 모양 검수 필요.
- 2026-11-04 (per-skin beanie + hat colour, `feat/skin-owner-edit`): 
  - 비니 초안 `assets/headwear_beanie.draft.json` (168 texels, 크라운·앞 3행·옆 3행·뒤 4행, 챙 없음).
  - `POST /api/v1/jobs/{id}/attributes {headwear: none|cap|beanie, hat_color?: "#rrggbb"}`. 색은 이 스킨 단위 `hat_color`; 잘못된 색은 400. 기본색: cap `#e9eef3`, beanie `#1f1f1f`.
  - 편집기: 모자 선택 + 색 선택기. 선택 시 해당 모자의 기본색으로 바뀌고, 사용자가 고른 색은 유지. 새로고침 후에도 저장된 색을 표시.
  - 브라우저 CDP 6/6 (비니 선택 → 어두운 색으로 3D 반영 → 색 선택기 #1f1f1f). 스크린샷 `/tmp/mecheck/shots/15_beanie_dark.png`.
  - 검증: `tests/test_skin_jobs_api.py` 16 (비니·색·잘못된 색 포함).
- 2026-11-04 (results UI cleanup, `feat/results-ui`): 사용자 요청 3건.
  - 로딩 바 아래 `보통 20~40초 걸려요. 창을 닫지 말아 주세요.` 힌트 삭제 → 같은 날 복구하고 시간만 `보통 10초 정도 걸려요. 창을 닫지 말아 주세요.` 로 바꿈 (`.loading-hint` 스타일 복원). 진행 바와 `loading-stage` 단계 문구는 유지.
  - 후보 카드의 `스킨 편집 ✏️` 버튼 삭제. 사이드바의 `편집` 버튼과 `SkinEditor` 모달은 유지.
  - 후보 카드를 원본보다 크게: `Skin3DViewer` 에 선택적 `className` 을 추가하고 후보 카드는 `width: min(300px, 100%)` + `aspect-ratio: 13 / 18` 로 CSS sizing. 데스크톱 후보 카드 300px, 뷰어 약 258×357, 원본 사진은 기존 200×280 유지. 720px 이하에서는 후보 카드 패딩만 10px 로 줄여 360px 뷰포트에서 뷰어 220×305, 가로 스크롤 없음. 편집기 뷰어는 360×480 그대로.
  - 원본 카드의 다운로드 버튼은 `margin-top: auto` + `padding-top: 12px` 로 카드 하단에 맞춰 후보 카드 버튼과 같은 높이에 정렬.
  - 검증: `npm run lint` / `npm run build` green. Headless Chrome 1440×1000 및 360×800, 후보 1개와 3개 모두 확인. 3후보 데스크톱은 `[원본+후보1] / [후보2+후보3]`, 360px에서는 세로 1열, `scrollWidth` = viewport(1440/360). 로딩 힌트 0개, 후보 편집 버튼 0개, 사이드바 편집 버튼 1개, 원본/후보 다운로드 버튼 y좌표 일치(1391px). `.venv/bin/python -m pytest -q` → **726 passed, 2 skipped** (115.16s, 2회 실행 중 108.22s).
  - 리스크: 시각 확인은 mock transport 기반이며 실제 사진/실기기 확인은 수동 후속. 320px 미만에서는 기존 고정 200×280 원본 카드가 넘칠 수 있다(이번 변경 전부터 존재).

- 2026-11-05 (원본 사진 무보존, `fix/no-photo-retention`, off `origin/master`): 공개 사이트가 업로드 원본을 `/static/skins/input_*`로 저장하고 `data.input`으로 노출하던 문제, 처리 과정 시트가 원본 사진을 포함하던 문제를 제거했다.
  - 백엔드: `quality.inspect()`가 `bytes`를 직접 읽어 앱 소유 임시 파일을 만들지 않는다. `input_*` 저장과 응답 `input` 필드를 제거했고, `steps_sheets(..., privacy=True)`로 공개 시트를 만든다.
  - 처리 과정 시트: 공개용은 `panel_quality`(텍스트 지표), `panel_mask_silhouette`(SCHP class map만), `panel_swatches`(측정 색 칩), `atlas`/`uvmap`/`preview`로 구성. 사진 패널(`s0`, `s1`, `mask`, `reject`)은 CLI 로컬(`privacy=False`)에만 남는다.
  - 정리: `scripts/purge_photo_artifacts.sh --yes`가 `input_*`, `steps/*`, `private/inputs/*`를 삭제하고 결과 스킨은 남긴다. `cleanup_static.sh`는 `input_*`를 나이와 무관하게 삭제하는 안전망을 갖는다. 작업 트리에서 30 input + 228 steps를 정리했고 결과 스킨 444장은 유지됐다.
  - 문구: 푸터/README/deployment를 "업로드한 사진은 서버에 저장되지 않습니다"로 갱신. 원본 비교 카드는 master에 이미 없고, `feat/skin-owner-edit`는 rebase 후 private input 저장·`job_input`·`input` 필드를 제거해야 한다(Task 6).
  - 검증: `pytest -q` → **731 passed, 2 skipped** (105.90s, exit 0); `npm run lint` exit 0; `npm run build` green (기존 chunk 경고); `git diff --check` clean; `tests/test_cleanup.py` 2 passed.
  - 배포/정리 완료(2026-11-05): `master` = `3d017cb`; deploy run 41981142572 성공(2m13s); health ok. release clone purge: 선배포 2,559 input + 4,688 steps, 후배포 0 input + 56 steps 제거; 결과 스킨 9,948장 유지. main dev checkout도 5,244 input + 10,646 steps + 180 private input 제거(21,068 result skins 유지). 오래된 URL은 404이며 Cloudflare 캐시·백업/스냅샷은 수동 확인 대상.
  - 남은 위험: root의 실행 중 프로세스 접근, Cloudflare TLS 종단, Starlette 대용량 업로드 스풀, job record의 옷 천 크롭(원본 아님).
  - 후속(Task 6, `fix/owner-edit-no-photo`): `feat/skin-owner-edit`의 `private/inputs` 저장, `job_input` 엔드포인트, job record `input` 필드를 제거했다. 원본 비교 카드는 master의 UX 정리대로 제거된 상태를 유지한다(업로드 영역의 `선택한 사진` 미리보기는 로컬 object URL). 후보 카드의 `스킨 편집` 버튼은 per-skin editor 진입점으로 유지한다. 이 머지로 owner-edit 브랜치도 원본을 보관하지 않는다.

- 2026-11-05 (per-skin editor live, `feat/skin-owner-edit` → master, PR #105): 웹에서 스킨별 마스크 편집기를 배포했다.
  - 준비도 점검: #103의 required check가 red였던 원인은 `test_photo_changes_the_seed_for_hair`가 SCHP 모델 설치 여부에 의존한 것. #104에서 deterministic centre-bangs stencil을 주입해 SCHP/VLM 없이도 통과하게 했고, job mode의 개발자 draft 경로 안내를 "저장은 이 스킨에만 적용됩니다"로 교체했다. #104 CI `test`/`test-windows`/`web` green.
  - 검증: full suite **786 passed** (156.86s, 로컬 SCHP); `npm run lint`/`build` green; headless Chrome 로컬 스모크: 메인 페이지 생성 → 후보 `스킨 편집` → `/edit/{id}` 새 탭, job mode 주입(`data-job`/`MASK_EDITOR_JOB`), combo hidden, hint 교체, canvas 2, `/editor`·`/preview` 200.
  - 배포: master merge `bfa42fd`; deploy run 41986256587 성공(2m47s); health ok. 프로덕션 CDP 스모크: 실제 Gemini 생성 3후보 → `/edit/1004462b315c` 새 탭, job mode, hint, canvas 1(atlas), `/editor`·`/preview` 200. 스모크 산출물(job record 1 + skins 6장)은 삭제했다.
  - live: per-skin editor는 owner cookie 전용; 원본 사진 저장 없음; job record/overlay는 `backend/private/jobs` 0600, 14일 보관; cap/beanie는 스킨 단위 opt-in. 새 의존성 없음.
  - 리스크: job record는 파생 fabric crop을 포함하며 운영자가 읽을 수 있다; 편집기는 feature flag 없이 노출; `SKINMAKER_PARSING=0`에서는 기존 `test_generate_uses_hair_bbox_for_crown`이 실패한다(프로덕션은 parsing on). 프로덕션 headless 스모크는 canvas 1개(atlas)만 확인 — 3D 뷰어는 실제 브라우저에서 수동 확인 권장.

- 2026-11-05 (per-skin editor kill switch, `feat/job-editor-flag`): `SKINMAKER_JOB_EDITOR` 런타임 플래그 추가. 기본값 on.
  - `0/false/off/no/빈값`: job record/owner cookie를 만들지 않고, `/edit/{id}`·`/edit/lib/*`·`/api/v1/jobs/*`는 404, 응답 `data.job`은 null(프론트는 기존 미리보기 모달로 폴백). 생성/스킨은 정상.
  - `/api/v1/health`에 `job_editor: on|off` 표시. 기존 job record는 보존되어 다시 켜면 사용 가능.
  - 검증: `tests/test_features.py` 11 + `test_skin_jobs_api` flag-off/health 2; 관련 65 passed. `.env.example`/deployment/README/handover 갱신.

- 2026-11-05 (daily conversion stats, `feat/daily-conversion-stats`): 일별 변환 시도/성공 카운터 추가.
  - `backend/stats.py`: KST(UTC+9) 날짜별 `attempts`, `success`, `classic`, `slim`, `candidates`, `total_seconds`를 `backend/private/stats/daily.json`(0600, 비공개)에 원자적으로 기록. IP/쿠키/사진/사용자 식별자는 저장하지 않는다.
  - `_pipeline`: rate-limit/content-type 가드를 통과한 요청을 attempt로 기록하고, 성공 return 직전에 success/model/candidates/total을 기록. 실패 수 = attempts − success (rate-limited 요청은 attempt가 아님).
  - `scripts/daily_stats.py --days 30`: SSH에서 표로 조회. 파일은 14일 미디어 cleanup 대상이 아니라 합계가 유지된다.
  - 배포 테스트가 프로덕션 카운터를 오염시키지 않도록 `tests/conftest.py` autouse fixture가 stats 경로를 tmp로 격리한다.
  - 검증: `tests/test_stats.py` 4 + backend 통합 1; 관련 75 passed. README/deployment/handover 갱신.

- 2026-11-21 (문서/수치 정리, `docs/test-count-refresh`): 현재상태 수치를 실측값으로 갱신했다. 기준 `master` `10c56a9`.
  - `pytest -q` → **804 passed in 155.27s** (로컬 SCHP 포함), `pytest --collect-only -q` → 804. README 의 721(3곳)과 이 문서 §2 의 728 을 **804** 로 바꿨다.
  - `docs/pipeline_overview_ko.md` 는 2026-11-02 스냅샷이라 본문 수치(675)를 유지하고, 상단과 §7.3 에 최신 수치는 README/§2(804)를 따르라는 안내만 추가했다. `docs/devbox.md` 실행 예시 주석과 `.github/pull_request_template.md` 예시는 특정 수치 대신 일반 표기로 바꿔 같은 드리프트가 재발하지 않게 했다.
  - 과거 세션 기록·`docs/ledger`·`docs/superpowers` 의 역사값(477/513/539/610/675/728/786 등)은 2026-10-27 감사 교훈대로 건드리지 않았다. 현재 수치의 단일 출처는 README 와 이 문서 §2 다.
  - README 저장소 구조의 `deploy/ ... (예정)` 표기를 실제 배포 상태에 맞게 고쳤다.
  - 미추적 모델 가중치: `assets/yolov8n.pt`(6.3MB)를 실수 커밋하지 않도록 `.gitignore` 에 `*.pt` 를 추가했다(파일은 로컬에 유지). `scripts/build_pack_review.py` 는 기존 방침대로 로컬 유지.
  - 저장소 소유자가 "머지가 필요할 때 admin bypass" 를 승인해 `AGENTS.md` 에 기록했다. 적용 범위는 승인 부재분만이며 CI green 은 유지한다.
  - 검증: `pytest -q` 804 passed (위), `npm run lint` exit 0, `npm run build` green (기존 chunk 경고), `git diff --check` clean.

- 2026-11-21 (Minecraft GUI theme, `feat/minecraft-theme`): 공개 페이지를 마인크래프트 GUI 스타일로 바꿨다.
  - 배경: `wallpaper.png`(2.6MB)·`wallpaper-mobile.png`(1.8MB) 삭제 → 64×64 dark dirt tile(692B)을 64px 반복 + 64px 블록 seam + fixed vignette. 모바일도 같은 패턴(별도 이미지 없음).
  - 폰트: NeoDunggeunmo(SIL OFL 1.1, 44KB woff2)를 `frontend/public/fonts/`에 자체 호스팅하고 OFL 파일 + `preload`. 16/32/48px 그리드, `font-synthesis:none`, no antialias.
  - UI: `index.css`에 palette/bevel token, `App.css` 전체를 MC 패널/버튼/입력으로 교체. 반경 0, 2px 검정 테두리, inset bevel. primary(변환/다운로드/촬영/크롭)=#2f7d4f 초록, secondary=#6b6b6b 회색, danger=#a8433e 빨강, accent emerald/gold, focus 2px gold.
  - 범위: container, upload, result card, analysis/chips/table, settings, steps/lightbox, sidebar, editor, crop, camera, loading, footer, QR.
  - QA 수정: ≤1000px에서 고정 `☰ 스킨 목록`이 container/title을 덮지 않게 margin-top 80px; 모바일 편집기 360px 고정 폭 → `editor-viewer` width min(360px,100%) + aspect 3/4 + modal max-width; 후보 카드 `스킨 편집 ✏️`의 컬러 이모지 제거; dialog programmatic focus의 gold outline 제거; 크롭 primary green.
  - A/B: before/after `out/theme/` (desktop 1440×1000 initial/settings/result/sidebar/editor/lightbox, tablet 800/1024, mobile 390×844 initial/settings/result/editor/sidebar). 모든 폭에서 `scrollWidth == innerWidth`, console errors 0. README 스크린샷을 `docs/assets/screenshots/minecraft-theme.png`로 교체.
  - 검증: `npm run lint` exit 0, `npm run build` green(기존 chunk 경고), `pytest -q` → **804 passed in 165.52s**, `git diff --check` clean. `/fonts/NeoDunggeunmo.woff2`·`/dirt-dark.png` 200, `/wallpaper*.png` 404.
  - 리스크: pixel font는 16/32/48 배수에서만 선명; hover gold on #7f8a7f는 대비가 낮음(장식적 상태); 네이티브 range/checkbox/select는 브라우저별 차이; QR은 스캔성을 위해 흰 배경 유지; 3D/캔버스는 기존 nearest filter 유지.
  - 잔여(2026-11-21): Cloudflare edge가 이전 `/wallpaper.png`를 아직 HIT로 서빙(모바일은 404). release `dist`에는 없고 HTML/CSS 참조 0; API 토큰이 없어 purge는 대시보드 수동.

- 2026-11-21 (머리색 직접 지정 UX, `fix/hair-color-picker`): 체크 전에는 색상 선택기를 숨긴다.
  - 원인: 라벨 `htmlFor`가 체크박스가 아니라 색상 input(`hair-color`)을 가리켜, 텍스트 클릭이 체크 대신 색상 선택기를 열었다. 색상 input도 `hairColorOn`과 무관하게 항상 렌더링됐다.
  - 수정: `htmlFor="hair-color-on"`, `{hairColorOn && <input type="color" ...>}`. 체크 해제 시 숨김(값은 유지), 생성 요청은 기존처럼 `if (hairColorOn)`일 때만 `hair_color` 전송.
  - 체크박스 18→22px (`input[type=checkbox]`, `.skin-checkbox`).
  - 검증: lint/build green; CDP 1440/390에서 초기 `#hair-color` 없음 → 라벨 클릭 시 체크+표시 → 재클릭 시 숨김 → 직접 클릭 시 표시; 22×22; `scrollWidth == innerWidth`; console errors 0. `pytest -q` → **804 passed in 155.56s**.

- 2026-11-21 (결과 카드 버튼 높이 정렬, `fix/card-button-height`): 결과 카드의 `스킨 편집`과 `스킨 다운로드` 버튼 높이가 달랐다.
  - 원인: `.edit-btn` padding 6/10 vs `.download-btn` 10/16 + `margin-top: 15px`.
  - 수정: `.card-actions` `align-items:center`; `.card-actions .edit-btn` padding 10/16; `.card-actions .download-btn` margin-top 0. 결과 카드에만 적용, 사이드바/카메라/편집기 `.edit-btn`과 `.editor-download` 불변.
  - 검증: CDP 1440/390에서 두 버튼 `height 43.1875`, `top` delta 0; 390 가로 스크롤 없음; console errors 0. `npm run lint`/`build` green; `pytest -q` → **804 passed in 155.90s**.

- 2026-11-21 (결과 카드 지형 배경, `feat/candidate-terrain-bg`): 결과 카드의 3D 뷰어에 사용자 제공 `terrain_screenshot.webp`(1080×607, 93KB)를 배경으로 넣었다.
  - 파일: 루트 `assets/`(모델/데이터, Vite 미포함)에서 `frontend/src/assets/terrain_screenshot.webp`로 이동; Vite가 `dist/assets/terrain_screenshot-<hash>.webp`로 해시.
  - CSS: `.candidate-viewer`에만 `linear-gradient(180deg, rgba(0,0,0,.10), rgba(0,0,0,.42))` + `cover`, `center 60%`. `.skin-viewer`/`.editor-viewer`는 기존 다크 배경 유지(편집기 제외).
  - 검증: CDP 1440/390에서 후보 카드 background-image에 terrain 포함, 리소스 로드 200, 편집기 background-image `none`; 390 가로 스크롤 없음; console errors 0. lint/build green; `pytest -q` → **804 passed in 155.82s**.
  - 리스크: 가로 16:9 원본을 세로 뷰어에 cover로 잘라 왼쪽 나무 일부가 잘림; 93KB 추가.

- 2026-11-21 (후보 카드 지형 배경 확대/오버레이 제거, `feat/terrain-bg-zoom`): 후보 카드 지형 배경에서 어두운 gradient를 제거하고 `background-size: auto 130%`로 확대했다.
  - `.candidate-viewer`: `background-image: url('./assets/terrain_screenshot.webp')`, `auto 130%`, `center 60%`; `border`/`box-shadow` 유지.
  - 의도: 지형 특징을 30% 키워 캐릭터가 상대적으로 작아 보이게. 3D 모델/카메라 자체 크기는 불변.
  - 검증: CDP 1440/390에서 `backgroundImage`에 gradient 없음, `backgroundSize: auto 130%`, terrain 로드; 390 가로 스크롤 없음; console errors 0. lint/build green; `pytest -q` → **804 passed in 154.18s**.

- 2026-11-21 (결과 카드 문구/여백, `feat/card-preview-spacing`): 메인 문구에서 '전신'을 빼고 `당신의 사진을 첨부해주세요!`로 바꿨다. 결과 카드 뷰어와 버튼 사이 여백을 16px로 넓혔다.
  - `.card-actions { margin-top: 16px; }`; 편집기 모달의 뷰어↔옵션 간격(10px)은 불변.
  - 검증: CDP 1440/390에서 뷰어 하단↔버튼 상단 gap 16px, 편집기 gap 10px, 390 가로 스크롤 없음, console errors 0. lint/build green; `pytest -q` → **804 passed in 154.12s**.

- 2026-11-21 (배경 복원 + 카메라 버튼 보라색, `feat/wallpaper-purple-camera`): 배경을 흙 타일에서 예전 Minecraft wallpaper로 되돌리고 카메라 업로드 버튼을 보라색으로 바꿨다.
  - 배경: `frontend/public/wallpaper.png`(2.6MB)·`wallpaper-mobile.png`(1.8MB)를 87e263d에서 복원. `index.css` html:root `url('/wallpaper.png')` cover/center top/no-repeat/scroll, ≤720px `wallpaper-mobile.png`; dirt layer/vignette/`image-rendering:pixelated` 제거. `dirt-dark.png`(692B)는 미참조로 유지.
  - 카메라: `--mc-purple:#7a3fb5`, `--mc-purple-hover:#9250d0`; `.camera-btn` base/hover 흰 글자; disabled는 기존 회색.
  - 검증: CDP 1440/390에서 wallpaper 1920×1080 / mobile 1080×1920 로드, camera base rgb(122,63,181), hover rgb(146,80,208), disabled rgb(63,63,63); 390 overflow 없음; console errors 0. lint/build green; `pytest -q` → **804 passed in 156.64s**.
  - 리스크: 페이지 전송량 +4.4MB; 밝은 배경 위 다크 패널 대비는 스크린샷 확인. README 스크린샷도 현재 랜딩 화면으로 교체.

- 2026-11-21 (스킨 목록 새로고침 유지, `fix/persist-skin-history`): `skinHistory`가 메모리 상태뿐이라 새로고침 시 사이드바 목록이 초기화되던 문제.
  - `frontend/src/skinHistory.js`: localStorage 키 `skinmaker.history.v1`; lazy initializer로 복원, `useEffect`로 생성/삭제 시 저장. 로드 시 URL(`/static/skins/*.png`), steps(`/static/steps/*.png`), model, 12-hex jobId 검증; 14일 지난 항목 제거; 최대 100개; JSON/quota 오류는 무시.
  - 생성 pair에 `createdAt` 추가. 현재 결과 섹션은 세션 상태라 새로고침 시 비어 있고, 사이드바 목록만 복원된다.
  - 검증: CDP 1440/390에서 생성→새로고침 badge/list 1 유지, 썸네일 64×64 로드; 삭제→새로고침 0/빈 메시지; 150개+`javascript:`+15일 지난 항목 주입→100개만 남고 unsafe/expired 제거; 모바일 overflow 없음; console errors 0. lint/build green; `pytest -q` → **804 passed in 154.17s**.
  - 리스크: localStorage는 브라우저/오리진별. 14일 TTL은 서버 기본 보존기간과 동일(설정을 늘리면 오래된 항목이 일찍 사라짐).

- 2026-11-21 (후보 카드 지형 배경 160%, `feat/terrain-bg-160`): `.candidate-viewer`의 `background-size`를 `auto 130%`→`auto 160%`로 더 확대했다.
  - 3D 모델/카메라 크기는 불변; 배경 특징이 더 커져 캐릭터가 상대적으로 작아 보임. 편집기는 다크 배경 유지.
  - 검증: CDP 1440/390에서 computed `auto 160%`, terrain 로드, 390 가로 스크롤 없음, console errors 0. lint/build green; `pytest -q` → **804 passed in 154.06s**.

- 2026-11-21 (결과 제목 제거, `feat/remove-result-heading`): 결과 영역의 `생성된 64×64 스킨 후보 N종` h2를 삭제했다.
  - 제목이 주던 상단 여백은 `.result-section { margin-top: 20px; }`로 보완. 모바일에서 결과로 스크롤할 때 고정 `☰ 스킨 목록` 버튼이 첫 줄을 덮지 않도록 `scroll-margin-top: 80px` 추가.
  - 검증: CDP 1440/390에서 해당 문구/h2 0, result-note·카드 1 정상, config↔result gap 20px, 390 overflow/콘솔 에러 0. lint/build green; `pytest -q` → **804 passed in 154.96s**.

- 2026-11-21 (새 미리보기 배경 + 공식 스킨 페이지 링크, `feat/official-skin-link`): 사용자 제공 `terrain_screenshot.png`(1376×768 RGBA, 1.7MB)를 WebP 104KB로 변환해 기존 `terrain_screenshot.webp` 경로에 연결했다(내용 교체). 결과 영역에 `공식 스킨 관리 페이지 열기` 버튼(`https://www.minecraft.net/en-us/profile/skin`, 새 탭, noopener/noreferrer)과 "다운로드한 PNG를 자바 에디션 공식 페이지에서 업로드하세요." 힌트를 추가했다.
  - 배경은 `.candidate-viewer` `auto 160%` 유지. OAuth 직접 적용은 공개 데모 보안 부담 때문에 넣지 않았다.
  - 검증: CDP 1440/390에서 버튼 href/target/rel·힌트, 새 배경 `terrain_screenshot-DsTY2quu.webp` 로드(1376×768), 390 overflow/콘솔 에러 0. 공식 URL은 301→`msaprofile` 200. lint/build green; `pytest -q` → **804 passed in 157.33s**.
  - 리스크: 공식 페이지는 Microsoft 로그인 후 자바 에디션 스킨을 수동 업로드해야 한다. Bedrock은 웹에서 바로 적용할 수 없다.

- 2026-11-21 (새 배경 + 미리보기 캡처, `feat/preview-capture-and-bg`): 사용자 제공 `terrain_screenshot.png`(1376×768, 1.6MB)를 WebP 99KB로 변환해 기존 `terrain_screenshot.webp` 경로에 연결했다. 결과 카드에 `캡처` 버튼을 추가해 현재 3D 카메라 뷰를 투명 PNG(`skin_preview_N.png`)로 다운로드한다.
  - `Skin3DViewer`를 `forwardRef`로 바꾸고 `capture()` 노출; Canvas `alpha:true` + `preserveDrawingBuffer:true` + clear alpha 0, `toBlob('image/png')`. CSS 지형 배경은 canvas 밖이라 캡처에 포함되지 않는다.
  - `App.jsx`: previewRefs, 캡처 버튼, 실패 시 inline notice, 파일명. `.capture-btn` 패딩은 카드 액션 높이에 맞춤.
  - 검증: CDP 다운로드 `skin_preview_1.png` → 252×350 RGBA, alpha (0,255), transparent 58,735 / opaque 29,013; 1440/390 레이아웃·overflow·콘솔 에러 0; 새 배경 `terrain_screenshot-Bn278E7E.webp` 로드; lint/build green; `pytest -q` → **804 passed in 154.72s**.
  - 리스크: 현재 보고 있는 카메라 각도로 캡처된다(정면 고정 아님). 다운로드 위치/동작은 브라우저 설정을 따르고, 투명 PNG는 뷰어에 따라 체커보드로 보일 수 있다.

- 2026-11-21 (체형 선택 UI, `feat/body-type-picker`): 설정 패널의 `스킨 모델` select와 설명을 제거하고, 업로드 영역의 선택 사진(없으면 업로드 패널) 아래에 `BodyTypePicker` 카드 2개를 항상 표시·중앙 정렬로 추가했다.
  - `BodyTypePicker.jsx`: fieldset/radio, `클래식 (팔 4px)`/`슬림 (팔 3px)` 텍스트 위 + 정면 선화 SVG(팔 8 vs 6 단위), 선택 시 금색 테두리/눌린 베벨, 키보드 포커스, 로딩 중 disabled.
  - `skinModel` state/API 불변; 생성 시 선택한 `skin_model` 전송.
  - 검증: CDP 1440/390 초기 picker/2 icons/classic, `#skin-model` select 0, 사진 선택 후 picker top > photo bottom, slim 선택 생성→history `model=slim`, 390 overflow/콘솔 에러 0. lint/build green; `pytest -q` → **804 passed in 155.09s**.
  - 리스크: 사진 선택 전에도 표시(요청). 좁은 화면에서는 카드 2개가 2행으로 wrap될 수 있다.

- 2026-11-21 (업로드 화면 순서/카메라 문구, `feat/upload-layout-order`): 제목 아래 `당신의 사진을 첨부해주세요!`를 삭제하고, 업로드 패널 → 설정 → 선택한 사진 → 체형 카드 → 스킨 변환하기 순서로 재배치했다.
  - `config-section`을 `.upload-section` 전체 폭 grid item으로 이동(`margin:0`); `convert-group`을 체형 카드 뒤로 이동해 `width:min(360px,100%)`, `min-height:52px`, 중앙 정렬. 파일 패널은 파일 선택만 남기고 `.file-picker`를 두 행 span으로 세로 중앙.
  - 카메라 모달 문구 `전신이 화면에 들어오도록 맞춘 뒤 촬영해주세요.` → `상반신만 나와도 됩니다.`.
  - 검증: CDP 1440/390에서 subtitle 0, config inside upload-section, 초기 order panels→settings→picker→convert, 사진 선택 후 settings→photo→picker→convert, convert center 720/195·width 360/342, disabled/hint 초기, camera dialog 문구, 생성 카드 1; overflow/콘솔 에러 0. lint/build green; `pytest -q` → **804 passed in 154.49s**.
  - 리스크: 파일 패널은 이제 파일 선택만 있어 비어 보일 수 있고, 모바일에서 변환 버튼은 전체 폭이 된다.

- 2026-11-21 (공식 페이지 버튼 위치, `feat/official-link-position`): 결과 영역에서 `공식 스킨 관리 페이지 열기` 행을 후보 카드 아래·분류 결과 위로 이동했다. `.official-skin-row { margin: 8px 0 0; }`로 카드↔버튼 8px, 버튼↔분류 18px 간격.
  - 검증: CDP 1440/390에서 `compare-grid.bottom < official.top`, `official.bottom < analysis.top`; 버튼 라벨/힌트 유지; overflow/콘솔 에러 0. lint/build green; `pytest -q` → **804 passed in 154.42s**.

- 2026-11-22 (새 결과창 배경 + 잔디 파비콘, `feat/grass-favicon`): 사용자 제공 `terrain_screenshot.png`(1376×768, 1.8MB)를 WebP 114KB로 변환해 기존 `terrain_screenshot.webp` 경로에 연결(160% 유지). Vite 기본 `favicon.svg`를 삭제하고, 16×16 잔디 블록 `favicon-minecraft.svg`를 추가해 `index.html`에서 `sizes=any`로 링크했다. description의 `전신`도 제거.
  - 검증: favicon 링크/200, 기존 `favicon.svg` 404; 16/32/128px 렌더 확인; 배경 `terrain_screenshot-DUC_lzYO.webp` 로드; 1440/390 overflow/콘솔 에러 0. lint/build green; `pytest -q` → **804 passed in 155.02s**.
  - 리스크: 브라우저 favicon 캐시는 새 파일명으로 회피했지만 hard refresh가 필요할 수 있다. 배경 PNG는 WebP로 최적화했다.

- 2026-11-22 (선택 사진 112px + 외부 링크 아이콘, `feat/selected-photo-icon`): `.selected-photo img`를 56→112px로 2배 키웠다. `공식 스킨 관리 페이지 열기` 버튼에 16×16 외부 링크 SVG(오른쪽 위가 열린 사각형 + 대각선 화살표)를 텍스트 끝에 추가하고, 버튼을 `inline-flex`/`gap:8px`/`nowrap`으로 정렬했다.
  - SVG는 `currentColor`·`aria-hidden`이라 hover 금색이 함께 적용된다.
  - 검증: CDP 1440/390에서 선택 사진 112×112, SVG가 버튼의 마지막 자식·16×16, `href`/`target`/`rel` 유지; overflow/콘솔 에러 0. lint/build green; `pytest -q` → **804 passed in 154.20s**.
  - 리스크: 좁은 화면에서 선택 사진 행이 wrap될 수 있지만 중앙 정렬·가로 스크롤 없음.

- 2026-11-22 (편집기 MC 테마, `feat/editor-mc-theme`): `/edit/{id}` 마스크 편집기(`tools/mask_editor`)를 메인 앱과 같은 MC GUI 테마로 맞췄다.
  - `index.html` 인라인 CSS 교체: NeoDunggeunmo(self-hosted), 다크 팔레트(`#14100c`/`#241f1a`), 2px 검정 테두리 + inset bevel, 모서리 반경 0. 버튼은 회색 기본·`저장`/`이 스킨 만들기` 초록 primary·active는 금색 테두리/눌린 bevel. select/checkbox/color/file 입력과 스크롤바를 다크 슬롯으로, 포커스는 금색 링.
  - `viewer.js` 3D scene 배경 `#eef1f4` → `#17130f`; `atlas.js`는 아틀라스 배경·빈 면 veil·격자/면 테두리·라벨·hover를 다크로 (L1 파랑 / L2 주황 마스크 색은 유지); `app.js`는 job 모드에서 동적으로 붙는 링크·모자 라벨 폰트를 13 → 16px로 통일.
  - job 모드에서 내용이 없는 `조합 미리보기` 제목을 숨기고(`#comboTitle`), 모바일 grid를 `minmax(0, 1fr)`로 바꿔 390px에서 가로 스크롤을 없앴다. `tools/mask_editor/app.py`에 `/fonts` mount와 잔디 파비콘 라우트를 추가해 standalone dev 에디터도 같은 폰트/아이콘을 쓴다.
  - 검증: mock 생성 → `/edit/{id}` job 모드 CDP에서 body `rgb(20,16,12)`, NeoDunggeunmo 로드, panel `rgb(36,31,26)`, viewer/atlas `rgb(23,19,15)`, 저장 버튼 `rgb(47,125,79)`, 일반 버튼 `rgb(107,107,107)`, active 금색; `#comboPanel`/`#comboTitle`/`#srcBtn` hidden; 390px layout viewport 390·overflow 0·콘솔 에러 0. `node --check` 3종 + `atlas.test.mjs` 7 passed; `pytest -q` → **804 passed in 157.14s**.
  - 리스크: 시각 변경만이라 편집 동작/마스크 색은 불변. `/edit/lib` 스크립트는 1시간 캐시되므로 배포 후 열려 있던 탭은 hard refresh가 필요할 수 있다.

- 2026-11-22 (3D 뷰어 지연 로딩, `feat/lazy-viewer`): 첫 화면 번들에서 three.js를 분리했다. `Skin3DViewer`와 `SkinEditor`를 `React.lazy` + `Suspense`로 바꾸고, `vite.config.js` `manualChunks`로 three/react 벤더 청크를 나눴다.
  - 결과 카드의 lazy fallback은 같은 지형 배경의 `.viewer-skeleton`(텍스트 `3D 불러오는 중…`, 1.4s pulse, `prefers-reduced-motion`에서 정지). 뷰어가 마운트되기 전에는 캡처 버튼을 `disabled`로 잠근다.
  - 크기(빌드 기준): 이전 단일 엔트리 `1,197.34 kB` (gzip `331.59 kB`) → 엔트리 `30.93` + react `239.10` + runtime `0.71` = **270.74 kB** (gzip **87.09 kB**), three `923.54 kB` (gzip 244.97)는 결과/편집기에서만 로드. 초기 JS raw -77%, gzip -74%. `index.html`에 three modulepreload 없음.
  - 검증: 로컬 프로덕션 빌드 CDP — 초기 로드에 three 요청 0·canvas 0, 생성 후 `three-*.js` 1회 요청·canvas 1·캡처 버튼 활성, 캡처 다운로드 `skin_preview_1.png`(PNG 시그니처) 생성, 사이드바 편집 모달(`SkinEditor` lazy) 정상. Slow 3G(60KB/s)에서 fallback 문구/비활성 캡처 확인, 390px 가로 스크롤 0, 콘솔 에러 0. lint/build green.
  - 리스크: 결과 카드에 짧은 스켈레톤이 보일 수 있다(로컬 즉시, 느린 회선에서 1~2초). 첫 생성 직후 캡처 버튼은 뷰어 마운트 전까지 비활성.

- 2026-11-22 (프론트 단위 테스트, `feat/frontend-tests`): `vitest` 5.1.1을 devDependency로 추가하고 `npm test`(`vitest run`)를 도입했다. `vite.config.js`는 `vitest/config`의 `defineConfig`로 바꾸고 `test.environment=node`, `src/**/*.test.{js,jsx}`를 수집한다.
  - `frontend/src/skinHistory.test.js` 12개: 유효 항목 정규화, URL 화이트리스트(`/static/skins/*.png`만), 잘못된/미래/만료 timestamp, 14일 경계(정확히 14일 통과·+1ms 탈락), flatUrl/steps/model/jobId 정리, 200자 절단, 100개 cap(최신 유지), JSON 손상/storage 예외, 저장 시 sanitise.
  - CI `web` 잡에 `npm test` 단계를 추가했고 `AGENTS.md` 커맨드에도 넣었다. 이후 프론트 PR은 lint/test/build를 모두 통과해야 한다.
  - 검증: `npm test` → **12 passed** (188ms), `npm run lint` clean, `npm run build` green.

- 2026-11-22 (스킨 기록 UI, `feat/history-ui`): 사이드바 기록에 생성 시점과 만료까지 남은 일수를 표시하고, 전체 삭제를 2단계 확인으로 추가했다.
  - `historyView.js`(신규): `daysLeft`(14일 TTL 기준 올림, 0 클램프), `createdAtLabel`(오늘/어제/n일 전), `isExpiringSoon`(2일 이하), `historyMeta`. TTL 상수는 `skinHistory.js`에서만 가져와 sanitiser와 UI가 어긋나지 않는다.
  - 사이드바 헤더에 개수 표시, 각 항목에 `오늘 · 14일 남음` 형태 메타. 2일 이하 항목은 금색 테두리 + 금색 만료 문구. `전체 삭제`는 `role="alertdialog"` 확인 패널을 거치고, 취소하면 유지, 삭제하면 localStorage까지 비우고 `스킨 기록을 모두 지웠어요.` 안내.
  - `historyView.test.js` 8개 추가 (vitest 총 20개): 14/13/1/0일 계산, 부분 일수 올림, 음수 클램프, 오늘/어제/n일 전, 미래 시각(clock skew), 2일 이하 경고, 만료 문구.
  - 검증: CDP에서 0·3·12·13·15일 전 항목을 seed → 15일 항목은 로드 시 sanitise로 제거(4개), `오늘 14일 남음`/`3일 전 11일 남음`/`12일 전 2일 남음`(금색)/`13일 전 1일 남음`(금색), 헤더 `(4)`, 확인 취소 후 4개 유지, 삭제 후 0개·빈 상태·안내·storage 0, 390px overflow 0, 콘솔 에러 0. lint/test/build green.
  - 리스크: 14일이 지난 항목은 이미 로드 시 사라지므로 `만료됨` 문구는 같은 세션에서 시간이 지난 경우에만 보인다.

- 2026-11-22 (편집기 브러시/단축키/모바일 툴바, `feat/editor-ux`): 마스크 편집기에 브러시 크기 1/2/4px, undo 깊이 표시, 단축키 도움말, 모바일 sticky 툴바를 추가했다.
  - `atlas.js` `brushCells(u, v, size, w, h)`(신규): 상자 안으로 클리핑된 정사각 브러시 셀. 짝수 크기는 오른쪽·아래로 앵커링해 커서 텍셀이 항상 칠해진다. hover 표시도 브러시 footprint 전체를 금색으로 외곽선 표시.
  - `app.js`: `paintTexel`/`paintFaceCell`이 `brushCells`로 스탬프(면 밖으로 새지 않음), `state.brush`는 localStorage(`skinmaker.brush.v1`, 1/2/4만 허용)에 저장, `1`/`2`/`4` 키로 변경. Undo/Redo 버튼이 `Undo (N)`/`Redo (N)`로 깊이 표시. `?` 키나 툴바 `?` 버튼으로 단축키 오버레이(role=dialog, Escape 닫기, 열 때 닫기 버튼 포커스).
  - `index.html`: 도구 그룹에 1px/2px/4px 버튼(`aria-pressed`), 기록 그룹에 `?`, 단축키 dl 오버레이, 980px 이하 툴바 `position: sticky`, 범례에 `1·2·4` 안내. `app.js` 캐시버스터 v=19.
  - `atlas.test.mjs` 2개 추가(총 9): 센터/짝수 앵커/모서리·상자보다 큰 브러시 클리핑, 모든 셀이 상자 안이며 이상한 size는 1px로 폴백.
  - 검증: job 모드 CDP — 초기 1px active/`aria-pressed=true`/status `1px`, 4px 클릭 후 storage `4`·active 1개·status `4px`, 4px 스탬프 `changes` 16셀·`Undo (1)`, undo 후 `Undo` 비활성·`Redo (1)`, 키 `2` → storage `2`, `?` 오버레이 10항목·포커스 `shortcutClose`·Escape 닫힘, 리로드 후 2px 복원, 390px overflow 0·툴바 `sticky`/`top:0`, 콘솔 에러 0. `node --check` 3종 + `atlas.test.mjs` 9 passed.
  - 리스크: 4px 브러시는 8×8 얼굴에서 16셀을 한 번에 칠하므로 미세 조정은 1px로 해야 한다. `1`/`2`/`4` 키는 입력 필드 밖에서만 동작.

- 2026-11-22 (접근성, `feat/a11y`): 키보드/스크린리더 경로를 정리하고 axe 스캔을 통과시켰다.
  - `useDialog`: Tab/Shift+Tab을 대화상자 안에서 순환(포커스 트랩), 포커스가 밖에 있으면 첫 요소로, Escape/복귀 동작 유지. CropModal·SkinEditor·서버 에러 오버레이에 적용된다.
  - 첫 탭 스톱에 `본문으로 건너뛰기` 링크(포커스 전에는 화면 밖, 금색 포커스 링), `.container`를 `<main id="main-content">`로, 사이드바를 `<aside aria-label="저장된 스킨 목록">`로 승격.
  - 결과 생성 시 `.sr-only role="status"`로 `스킨 후보 N개가 생성되었습니다.` 안내. CropModal alt를 한국어로.
  - 제목 레벨 정리: 카드/분류/목록/편집기/라이트박스 h3 → h2 (h1 다음 h3로 건너뛰던 문제). `.skin-card h2`는 기존 h3 크기(1.17em) 유지.
  - `prefers-reduced-motion: reduce`에서 모든 animation/transition을 0.01ms로 (3D 자동 회전은 원래 없음).
  - 대비 점검: `--mc-ink-faint` #a2957f on #241f1a = 5.55:1, on #2b2520 = 5.14:1; dim 8.19, gold 11.18 — 모두 AA 이상.
  - 검증: CDP 키보드 — 첫 Tab = 건너뛰기 링크(가시), Enter로 `#main-content` 포커스; 결과 생성 후 live region 문구; 편집기 다이얼로그 Tab 12회·Shift+Tab 12회 모두 내부 유지, Escape 닫힘 후 `edit-btn`으로 포커스 복귀; reduced-motion에서 transition 0.00001s. axe-core 4.10.2: 초기 화면 0 violations, 결과+사이드바 0 violations. 390px overflow 0, 콘솔 에러 0. lint/test(20)/build green.

- 2026-11-22 (로컬 전용 파일 정리, `chore/housekeeping`): 저장소에 계속 untracked로 남아 있던 로컬 QA 산출물을 `.gitignore`로 명시했다 — `docs/assets/qa/qa-overview.png`(284KB), `docs/assets/qa/qa-explainer.png`(540KB), `scripts/build_pack_review.py`. 셋 다 문서/코드에서 참조되지 않고(스크립트는 `out/production_benchmark/pack_review` 리뷰용, 이전 세션 방침도 "로컬 유지"), 파일은 디스크에 그대로 둔다.
  - `docs/handover.md` 상단 현재 상태를 2026-11-22 기준으로 갱신: Vitest 20 passed, lazy 3D 청크(초기 JS ~271 kB / three 924 kB 지연).
  - 검증: `git status --short` clean (세 파일 ignored), 문서 링크 grep에 참조 0.

- 2026-11-22 (편집기 옷/모자 속성 변경, `feat/editor-attributes`): 사진을 다시 올리거나 VLM을 다시 부르지 않고 `/edit/{id}`에서 상의·하의·소매·모자를 바꿀 수 있게 했다. `jobs` 레코드의 `observed`/attributes로 `R.render()`만 다시 돌린다.
  - `backend/jobs.py`: `ATTRIBUTE_CHOICES`(top_garment/bottom_garment/sleeve_len, 값은 `A.ENUMS`)와 `set_attributes`(병합·화이트리스트·최대 8개), `reset_attributes`, `MAX_ATTRIBUTE_CHANGES`. `set_headwear`는 `set_attributes` 위임으로 바꿔 다른 override를 지우던 동작을 수정. `hat_on_top`은 실제 모자(cap/beanie)를 고른 경우에만 true.
  - `backend/app.py` `POST /api/v1/jobs/{token}/attributes`: 새 `{"attributes": {...}, "hat_color": ...}`, 기존 `{"headwear": ...}`, `{"reset": true}` 지원. 응답에 effective `attributes`/`overrides`/`revision` 포함. 잘못된 key·값·빈 요청은 400, 소유자 검사는 기존과 동일.
  - 편집기 job 모드: 오른쪽 `스킨 속성` 패널(상의 11·하의 5·소매 4·모자 3 선택, 모자색). 변경 시 `/attributes` 저장 후 기존 `/preview`로 3D 즉시 갱신, 상태에 `저장됨 · revision N`, `사진 추정값으로` 초기화. 툴바에 있던 모자 컨트롤은 패널로 통합, `app.js?v=20`.
  - v1 범위: 머리 스타일/길이는 시드 마스크가 원래 속성 기준이라 제외(별도 PR). override는 그 스킨의 모든 후보에 공통 적용.
  - 테스트: `tests/test_jobs.py` 4개(병합/거부/초기화/hat_on_top) + `tests/test_skin_jobs_api.py` 2개(스킨별·검증·reset, 원본 불변 + render/preview 변화).
  - 검증: CDP job 모드 — 초기 `tee/shorts/short/none`, 상의 dress 변경 → `상의 저장됨 · revision 1` 후 `/preview` 재요청, 하의 skirt 리로드 유지, 모자 cap + `#ff0000` 후 상의 변경에도 4개 override 병합 유지, reset → `tee/shorts/short/none`·모자색 비활성, 390px overflow 0, 콘솔 에러 0. `pytest -q` → **810 passed**.

- 2026-11-22 (편집기 저장 안전장치·후보별 편집, `feat/editor-autosave`): 편집기 저장 흐름을 정리하고 후보 2/3도 편집할 수 있게 했다.
  - 저장 안전장치: 마스크 변경 시 `#saveState`가 `저장되지 않음`(금색)으로 바뀌고 4초 뒤 자동 저장. 수동 저장 시 대기 중인 자동 저장을 취소해 중복 저장 없음. 저장 안 된 변경이 있으면 `beforeunload` 경고. 저장 배지는 `저장됨 · rev N`.
  - 버튼 의미 정리: 툴바를 `저장하고 스킨 만들기`로 바꾸고(저장→`/render`), 결과 링크를 `스킨 PNG 다운로드`(download 속성)로. 파일 영역에 `저장 = 마스크만 · 스킨 만들기 = PNG 생성 (변경 후 4초 뒤 자동 저장)` 힌트와 `저장` 툴팁 추가.
  - 후보별 편집: `/edit/{token}?index=N`, 페이지에 `window.MASK_EDITOR_INDEX` 주입, 편집기 상단 `후보 1/2/3` 탭. 공유 `record["overlay"]`(모자 draft·legacy) + 후보별 `record["overlays"][index]`로 분리(`effective_overlay`), PUT 존재 index·preview/render/seed 모두 index 사용. 결과 카드의 `스킨 편집`이 `?index=`로 해당 후보를 연다. 잘못된 index는 404.
  - override 목록: `override_names`(baseline과 다른 마스크)와 항목별 `되돌리기`(기존 `/seed` baseline 사용, Undo 가능). 저장 응답이 목록·히스토리를 갱신.
  - 저장 기록: 후보별 최근 10개(총 2MB cap) `overlay_history`에 revision·시각·changed 저장. `POST /restore {index, revision}`로 새 리비전 생성하며 복원(이전 기록 유지), UI는 복원 후 새로고침.
  - 테스트: `test_jobs.py` 3개(후보별/공유 병합/복원·cap) + `test_skin_jobs_api.py` 2개(후보별·restore·404, `?index` 페이지 주입). CDP: dirty→beforeunload true→4초 자동 저장 rev1, 수동 저장 중복 없음(rev1→2), override 되돌리기 0개, rev4에서 rev1 복원→rev5, 후보2 편집 후 후보1 override 유지, `_c2.png` 다운로드 링크, 390px overflow 0, 콘솔 에러 0. `pytest -q` → **815 passed in 164.07s**, lint/test(20)/build green, atlas 9 passed.
  - 리스크: 자동 저장은 4초 idle 기준이라 즉시 탭을 닫으면 경고가 뜬다. 후보별 override는 각 후보의 baseline 기준이라 같은 마스크 이름이어도 후보마다 별도 저장된다. 저장 기록은 후보당 10개·2MB까지만 유지.

- 2026-11-22 (편집기 머리 스타일/길이, `feat/editor-hair`): `스킨 속성` 패널에 머리 스타일 8종과 길이 4종을 추가했다. VLM 호출 없이 `/attributes` → `/preview`로 재렌더된다.
  - `backend/jobs.py` `ATTRIBUTE_CHOICES`에 `hair_style`/`hair_length` 추가(값은 `A.ENUMS`). `seed_masks()`가 모든 hair 값의 마스크를 이미 만들고 스타일/길이와 무관하게 시드되므로, 속성만 바꿔도 baseline이 그대로 유효하다(변경 후 `override_names`가 늘지 않는 것을 테스트로 고정).
  - 편집기: `머리 스타일`(숏/픽시/보브/롱 스트레이트/롱 웨이브/컬리/포니테일/번)와 `머리 길이`(숏/미디엄/롱/베리 롱) 선택. 라벨은 필드별 텍스트 맵으로 분리(소매 `short`와 머리 `short` 충돌 제거). `jobHairWarning`으로 `short+pixie` ↔ `long/very_long` 모순 조합에 금색 경고(`⚠ 머리 스타일과 길이가 맞지 않아 머리가 잘릴 수 있어요`)를 표시하되 저장은 허용. `app.js?v=23`.
  - 테스트: `test_jobs` 1개(편집/초기화/잘못된 길이/override 불변), API 1개(재렌더·combo·override 불변·400·reset). CDP: bob/medium → bun/very_long 변경 시 3D 뷰어 픽셀 변화, `머리 길이 저장됨 · revision 2`, 리로드 유지, `(0)` override 유지, 모순 조합 경고, reset으로 bob/medium 복원·경고 제거, 390px overflow 0, 콘솔 에러 0. `pytest -q` → **817 passed**.
  - 리스크: 스타일·길이 조합이 어색하면 경고만 하고 저장은 허용한다(마스크가 서로 잘릴 수 있음). 머리 마스크 자체를 수정한 뒤 속성을 바꾸면 해당 값의 수정 마스크는 유지되고, 새 값은 그 값의 시드/수정 마스크를 쓴다.

- 2026-11-22 (스킨 속성 카테고리·사진값 비교·마스크 대상 통합, `feat/editor-attr-groups`): 편집기 오른쪽을 `스킨 속성` 중심으로 재구성했다.
  - 카테고리(접이식): 상의(top_garment, inner_top, sleeve_len, closure_type, collar_type, pocket_type, hood, hood_fit), 하의, 머리, 액세서리(headwear+색, neckwear), 얼굴(beard). 14개 마스크 속성 전부 편집 가능하도록 `ATTRIBUTE_CHOICES` 확장, `MAX_ATTRIBUTE_CHANGES`는 필드 수+1로 자동.
  - 속성별 사진 비교: `editor_payload`에 `photo_combo`(override 제외)와 `attribute_overrides` 추가. 각 행에 `사진: 티셔츠` 금색 배지+툴팁, 카테고리 `N 변경`, 헤더 `사진과 다른 속성 N개`, 모자색 변경 표시. `사진 추정값으로`로 전체 초기화.
  - 마스크 대상 통합: 기존 `마스크 편집 대상` 2단 그리드는 job 모드에서 숨김(`#maskTargetTitle/#kindTabs/#valueTabs`). 대신 접힌 `고급 · 마스크 직접 편집`에 key/value select와 현재 대상 라벨. 각 속성 행의 `마스크` 버튼이 그 값의 마스크를 대상으로 잡고 섹션을 열며, 속성 저장 후 대상도 그 key/value로 자동 동기화. `직접 칠한 마스크 (N)`으로 이름 변경(속성 변경과 구분).
  - 기준선 드리프트 수정: 속성 변경 시 `/editor`를 다시 받아 `state.masks`/`override_names`/history를 갱신하고 Undo를 비운다. 이전 baseline 시드가 가짜 override로 저장되던 문제(변경 후 5개 override) 해결, 이제 실제로 칠한 1개만 남는다. 저장 전 dirty 마스크는 속성 변경 전에 자동 저장.
  - 검증: CDP — 카테고리 5개/14 select/14 마스크 버튼, 초기 `사진 추정값 그대로`, dress 변경 → `사진: 티셔츠`·`1 변경`·헤더 1개·대상 `top_garment.dress`, 머리 행 `마스크` → 고급 열림·`hair_style.bob`, 헤어 텍셀 지우기 → `직접 칠한 마스크 (1)`·자동 저장 rev2, 고급에서 `neckwear.tie`로 이동, reset → `tee`·배지 0(칠한 마스크는 유지), 390px overflow 0, 콘솔 에러 0. `pytest -q` → **819 passed**.
  - 리스크: 속성 변경 시 마스크/Undo가 서버 기준으로 새로고침된다(속성 변경 전 dirty는 저장). `hood_fit`처럼 마스크 값이 일부뿐인 속성은 `마스크` 버튼이 유효한 첫 값(shallow)으로 폴백한다.

- 2026-11-22 (편집기 속성 변경 속도 개선, `perf/editor-fast-attributes`): 속성 `select` 변경 시 1~2초 걸리던 지연을 단일 왕복(~110ms, 아틀라스 타겟 전환 3~6ms)으로 줄였다.
  - `seed_context`를 `photo_attributes(record, index)` 기준으로 고정하고 `_BASELINE_CACHE` 키를 `(record["id"], index)`로 단순화: 속성을 바꿔도 baseline 시드가 흔들리지 않아 630ms짜리 `AS.seed_masks()` 재계산이 사라지고 가짜 override나 Undo 초기화도 불필요해졌다.
  - `preview_png(..., masks=None)`와 `render_candidate(..., include_flat=False)`: 미리보기에서는 저장된 overlay를 바로 쓰고 안 쓰는 `flat` 스킨 렌더·검증을 생략해 렌더 시간을 절반(~78ms → ~26ms)으로 단축. `override_names`도 `effective_overlay` 키만 비교하도록 최적화.
  - `POST /api/v1/jobs/{token}/attributes`가 `skin`(base64 PNG), `hat_mask`, `override_names`까지 한 번에 반환: 기존 3회 직렬 왕복(`POST /attributes` → `GET /editor` 673KB → `POST /preview` 673KB)과 ~1.35MB 전송을 **1회 왕복(~5KB)**으로 축소.
  - 프론트엔드(`app.js?v=28`): `select` 변경 즉시 아틀라스 마스크 타겟을 로컬에서 0ms 전환(`setKey`/`setValue`가 job 모드에서 불필요한 `/preview`를 부르지 않게 수정)하고, `/attributes` 응답의 `skin`으로 3D 뷰어와 `baseImg`를 바로 갱신.
  - 검증: CDP 실측 — `top_garment -> dress` 타겟 전환 **5.8ms** / 스킨 갱신 **110ms** (API 호출 1회), `hair_style -> bun` **3.9ms / 130ms** (API 1회), `headwear -> cap` **2.6ms / 136ms** (`headwear.cap` 마스크 병합 + `직접 칠한 마스크 (1)`, API 1회), 콘솔 에러 0. `pytest -q` → **821 passed**.

- 2026-11-22 (편집기 레이아웃 정리, `feat/editor-layout`): 상단 배너를 액션 바로 바꾸고 속성별 되돌리기를 추가했다.
  - 헤더: 제목 `skinmaker 3D attribute mask editor`와 튜토리얼 문구 삭제. 남는 것은 `저장`(#saveBtn), `저장됨 · rev N` 배지(#saveState), job 모드의 `저장하고 스킨 만들기`(+`스킨 PNG 다운로드`), 오른쪽 `?`(단축키). 기존 툴바 `저장`·`저장하고 스킨 만들기`는 헤더로 이동.
  - 현재 면 `이 면 지우기/채우기`와 `이 값만 seed로`는 job 모드에서 `고급 · 마스크 직접 편집` 안으로 이동(`#faceActions`, `#seedBtn`), `#fileSection`은 숨김. standalone 개발 편집기는 기존 배치 유지.
  - 속성 행마다 `↩` 버튼: 그 속성만 사진 추정값으로 되돌림. 변경되지 않은 행은 비활성. `POST /attributes`에 `{"reset_attributes": [key], "index": N}` 추가, `reset_attributes(record, keys)`가 해당 override만 제거(`headwear`면 `hat_color`도). 허용되지 않은 key는 400, 잘못된 index는 404.
  - `직접 칠한 마스크 (N)`과 `저장 기록`은 `<details>`로 접힘(비어 있으면 기본 접힘).
  - 검증: CDP — 헤더 버튼 3개 + 배지 + `?`만 존재, 제목 없음, 튜토리얼 문구 없음, 툴바에 저장 없음, `이 면 지우기`가 고급 섹션 안, `fileSection` hidden, 행 `↩` 14개 초기 비활성; `hair_style=bun`과 `top_garment=dress`를 바꾼 뒤 상의 `↩`만 누르면 상의는 `tee`, 머리는 `bun` 유지, 스킨 갱신·`상의 되돌림 저장됨 · revision 3`, 390px 가로 스크롤 0, 콘솔 에러 0. 단위/API 테스트 2개 추가. `pytest -q` → **823 passed in 167.15s**. 스크린샷 `out/theme/108-layout-header.png`, `109-layout-row-reset.png`, `110-layout-mobile.png`.
  - 리스크: `↩`는 속성 값만 되돌리며 칠한 마스크(`직접 칠한 마스크`)는 그대로 둔다. 되돌리기는 기존 `/attributes` 경로를 쓰므로 마스크 기준선 새로고침과 Undo 초기화가 함께 일어난다(속성 변경과 동일).

- 2026-11-22 (모바일 편집기 탭, `feat/editor-mobile-tabs`): 980px 이하에서 아틀라스/3D/속성을 한 번에 하나씩 보는 탭을 추가했다.
  - `main` 맨 위 `nav#mobileTabs`(`role=tablist`, 아틀라스/3D/속성). 데스크톱에서는 `display:none`, 모바일에서만 flex.
  - `body[data-mobile-tab]`에 따라 `.atlasPanel`/`.editor`/`.controls`를 하나만 표시(기본 atlas). 선택은 `localStorage('skinmaker.editorTab.v1')`에 저장되어 새로고침 후에도 유지.
  - `setMobileTab`/`initMobileTabs` (`window.maskEditor.setMobileTab` 노출): 클릭과 ArrowLeft/Right로 전환, 3D 탭으로 갈 때 `requestAnimationFrame` 뒤 `viewer.resize()` 호출로 숨겨져 있던 canvas 크기 보정.
  - `app.js?v=30`.
  - 검증: CDP 390px — 기본 atlas만 보임(tabs flex), 3D 탭에서 `.editor` block·canvas 520×620 표시, 속성 탭에서 `.controls` block, 새로고침 후 attrs 유지, ArrowLeft로 attrs→preview 이동·포커스 이동, 데스크톱 1440px에서 탭 hidden·세 패널 모두 block, 390px overflow 0, 콘솔 에러 0. `pytest -q` → **823 passed**, atlas 9 passed. 스크린샷 `out/theme/111-mobile-tab-atlas.png`, `112-mobile-tab-3d.png`, `113-mobile-tab-attrs.png`, `114-mobile-tabs-desktop.png`.
  - 리스크: 모바일에서는 한 번에 한 패널만 보이므로 3D와 아틀라스를 동시에 보며 칠할 수 없다(탭 전환 필요). 데스크톱 동작은 그대로.

- 2026-11-22 (버튼 문구, `feat/editor-download-label`): 헤더의 `저장하고 스킨 만들기`를 **`저장하고 스킨 다운로드`**로 변경했다. 동작(저장 후 `/render`, `스킨 PNG 다운로드` 링크 표시)은 그대로며 툴팁도 `…PNG를 내려받습니다`로 맞췄다. `app.js?v=31`.
  - 검증: CDP job 모드 — 헤더 버튼이 `저장` / `저장하고 스킨 다운로드` 두 개이고 옛 문구 없음, 클릭 후 `/static/skins/{token}_e{rev}_c1.png` + download 링크 표시, 콘솔 에러 0. 스크린샷 `out/theme/115-download-label.png`. `pytest -q` → **823 passed**.

- 2026-11-22 (개발자 에디터 선택 publish, `feat/editor-publish`): standalone 개발자 에디터에서 draft 전체가 아니라 **선택한 마스크 키만** 프로덕션 asset에 merge하는 기능을 추가했다.
  - `skinmaker/mask_publish.py`(신규): `diff_masks`, `merge_masks`. 선택 키만 `assets/attribute_masks.json`에 병합하고 결과를 `AM.validate_asset`로 검증, 이전 asset을 `out/mask_editor/backup/attribute_masks.<timestamp>.json`으로 백업, `attribute_masks_approval.json`(SHA/policy/approved_by)을 갱신한다.
  - dev editor `tools/mask_editor/app.py`: `GET /api/publish/diff`(draft/prod 키 수·added/changed/same/production_only), `POST /api/publish {keys}`. `SKINMAKER_EDITOR_ALLOW_PUBLISH=1`일 때만 동작(아니면 403). 테스트용 `SKINMAKER_MASKS_ASSET`/`SKINMAKER_MASKS_APPROVAL` 경로 override. 기존 token middleware가 `/api/*`를 보호한다.
  - UI: standalone 헤더 `프로덕션에 반영` 버튼(job 모드에서는 제거), diff 다이얼로그. **변경된 기존 키만 기본 체크**, 새 키는 기본 해제(현재 draft 56키 vs production 5키라 실수로 51개가 들어가는 것을 방지). 반영 후 SHA/백업/키 수 표시 + “테스트 후 커밋/PR/배포” 안내. `app.js?v=32`.
  - 프로덕션 반영은 기존처럼 커밋→PR→자동 배포로 한다(즉시 restart하는 우회 경로는 만들지 않음).
  - 테스트: `tests/test_mask_publish.py` 4개(diff, 선택 merge, 백업, SHA/오류) + `tests/test_mask_editor.py` 1개(flag off 403, diff, 선택 merge, unknown key 400). CDP: dev editor에서 `초안 키 56 · 프로덕션 키 5 · 변경 5 · 새 키 51`, 변경 5개 기본 체크, 새 키 1개 선택 반영 → asset 5→6키, approval SHA 갱신, 백업 파일 생성, 다이얼로그/상태 문구, 콘솔 에러 0. 스크린샷 `out/theme/116-publish-dialog.png`, `117-publish-done.png`.
  - 리스크: publish는 현재 체크아웃의 asset만 바꾸므로 배포 전까지 프로덕션에 적용되지 않는다. draft 전체를 승인하지 않도록 새 키는 기본 해제이며, 선택하지 않은 키는 건드리지 않는다.

- 2026-11-28 (개발자 에디터 실행 스크립트, `chore/editor-dev-script`): 개발자 마스크 에디터를 한 명령으로 띄우는 `scripts/editor_dev.sh`를 추가했다.
  - 토큰은 `out/mask_editor/access_token`에서 읽고, 없으면 `secrets.token_urlsafe(24)`로 만들어 600 권한으로 저장한다. `SKINMAKER_EDITOR_TOKEN` 환경변수가 있으면 그 값을 쓴다.
  - 기본 `PUBLISH=1`로 `SKINMAKER_EDITOR_ALLOW_PUBLISH=1`을 켜서 `프로덕션에 반영` 버튼을 사용할 수 있게 한다(`PUBLISH=0`이면 끔). 포트는 `PORT`(기본 8765)로 바꿀 수 있고, 이미 사용 중이면 종료한다.
  - `AGENTS.md` 커맨드 목록에 `./scripts/editor_dev.sh`를 추가.
  - 검증: `bash -n`, 실행 후 `GET /` 200, 토큰 없이 `/api/publish/diff` 401, 토큰과 함께 `draft_keys 56 / prod_keys 5` 응답, 8765 LISTEN 확인.

- 2026-11-28 (편집기 value 기억·값 단위 복원, `feat/editor-value-memory`): 마스크 편집 대상에서 key를 바꿔도 value가 첫 값으로 초기화되지 않게 하고, 현재 key/value만 사진 추정값으로 되돌리는 버튼을 추가했다.
  - `tools/mask_editor/selection.js`(신규): `pickValue`/`rememberValue`/`resolveMaskTarget`. 순서는 ① 새 key에 현재 값이 있으면 유지(예: `short`) ② 그 key에서 마지막으로 고른 값 ③ 첫 값. `selection.test.mjs` 5개로 규칙 고정.
  - `app.js`: `setKey`가 위 규칙 사용, `setValue`가 `state.lastValue` 기록, `setMaskTarget`이 `resolveMaskTarget`으로 폴백 시 상태줄에 `hood_fit은(는) shallow 값만 마스크가 있어 shallow로 맞췄어요` 안내. `app.js?v=33`.
  - 값 줄 끝에 `사진 추정값으로` 버튼: 현재 `key.value` 하나만 `/api/seed`로 복원하고 Undo 1스텝. standalone 전용(job 모드는 행별 `↩` 사용).
  - 테스트: `tests/test_mask_editor_atlas.py`에 `selection.test.mjs` 실행 추가. CDP 실측(standalone): `hair_style.curly` → `hair_length` → `hair_style` 복귀 시 `curly` 유지, `hair_length.very_long`도 유지, 공유 값 `short` 유지, `long_wavy` 칠한 뒤 복원 버튼 → 시드와 동일·다른 key 불변·Undo 1스텝, 콘솔 에러 0. `pytest -q` → **829 passed**.
  - 헤어 몸통 드레이프 조사 결과: `_hair_mask_grid`가 style∩length로 마스크를 적용하지만, 사진 드레이프가 있는 스타일(`long_straight`/`long_wavy`/`curly`)은 `render_body`가 먼저 per-column 드레이프를 그리고 마스크로 자르기만 하므로 **마스크로 늘릴 수 없고 줄일 수는 있다**. 다만 body.back은 드레이프가 0행이라 마스크로 줄일 대상이 없고, 실제 상한은 `hairstencil.STYLE_DRAPE`(front 11/back 12)다. 이 값 변경은 렌더 정책 변경이라 paired baseline이 필요해 이번 PR에서 제외하고 `docs/attribute-masks.md`에 근거를 남겼다.

- 2026-11-28 (에이전트 브라우저 QA 규칙, `chore/agent-qa-notes`): 이번 세션에서 CDP 검증 루프가 오래 걸린 원인을 `AGENTS.md`의 `## Browser QA (headless Chrome)` 섹션으로 문서화했다(코드 변경 없음).
  - 손실 근거: CDP 타임아웃 5회(`EXIT=124`, 약 12분+), 동일 QA 스크립트 재작성/재실행 6회. 원인은 ① 기존 `about:blank` 타깃에 붙으면 `Page.enable`이 멈춤 ② 이전 세션 Chrome 프로세스가 포트 9337/9341을 점유(`bind() failed`) ③ QA 스크립트 문법/좌표 버그 ④ 에디터 토큰 인증 미처리.
  - 규칙: 새 타깃 생성(`PUT /json/new`) 후 `Page.enable` 응답 확인 → 본 스크립트, 실행마다 새 포트/새 프로필, 포트 PID로만 종료, 실행 전 `node --check`, 페이지 표현식은 `JSON.stringify`, 좌표 클릭 대신 앱 API(`maskEditor.paintTexel`), 반복은 관련 테스트만·머지 전 전체 `pytest`.
  - 리스크: 문서만 변경. 다음 세션의 에이전트는 이 섹션을 읽고 같은 시행착오를 반복하지 않아야 한다.

- 2026-11-28 (헤어 몸통 드레이프 길이 연동, `fix/hair-drape-length`): `long_straight`/`long_wavy`/`curly`가 medium·long에서도 very_long처럼 허리까지 내려오던 문제를 고쳤다.
  - 원인: `hairstencil.STYLE_DRAPE`가 세 스타일 모두에 참조 드레이프 (front 11, back 12)를 주고 `render`가 길이와 무관하게 그대로 사용. `reference_pack.hair_body.l1_depth`도 하나의 very_long 실루엣이라 마스크로는 자를 수만 있고 줄일 수 없었다.
  - 수정: `style_drape(style, hair_length)`가 `min(스타일 행, LENGTH_BODY_ROWS[length])`(short 0/medium 2/long 6/very_long 10)로 캡, `cap_drape()`가 per-column 참조 캐스케이드를 그 행 수로 자르고 빈 면을 제거, `render`가 `hair_length`를 넘겨 캡 적용, `hairreport`도 같은 기대값 사용. 길이를 생략하면 기존 참조 행(11/12)을 유지한다.
  - A/B (합성 observed, noise off): 세 스타일 모두 short 11/12→**0/0**, medium →**2/2**, long →**6/6**, very_long →**10/10**. `short`/`bob`/`ponytail`/`bun`과 머리·앞머리·L2는 불변.
  - 골든 픽셀 베이스라인 갱신: `long` `aad4f2e43b6ed7a0→3ae4f6c3a81c3e18`, `very_long` `54bd7befaed3252e→279f327fa7961687`. `short`/`medium` 해시는 바이트 동일(폴백 스타일에 드레이프 없음).
  - 테스트: `test_hairstencil` 3개(길이 캡, 길이 미지정 시 참조 유지, `style_body_rows` 연동), `test_render` 기존 4개를 새 정책으로 갱신, `test_hairreport` 기대값 갱신. `pytest -q` → **832 passed in 212.49s**.
  - 스크린샷: `out/theme/119-drape-before.png`, `119-drape-after.png` (body front/back × short/medium/long/very_long).
  - 리스크: 프로덕션 렌더 정책 변경이다. 기존 생성물은 소급 변경되지 않고, 새로 생성/재렌더할 때만 짧아진다. long·very_long의 골든 해시가 바뀌므로 이후 픽셀 회귀는 새 해시가 기준이다.

- 2026-11-28 (핫픽스: /edit 모드 에디터 로딩 실패, `fix/editor-lib-allowlist`): 배포 후 `/edit/{id}`에서 아틀라스·속성 패널이 비어 있던 장애를 수정했다.
  - 원인: PR #145에서 `tools/mask_editor/selection.js`를 추가하고 `app.js`가 `import ... from './selection.js'` 하도록 바꿨지만, job 모드 파일 허용 목록 `EDITOR_LIB_FILES = {"app.js","viewer.js","atlas.js"}`에 넣지 않아 `/edit/lib/selection.js`가 404. ES 모듈 그래프가 끊겨 `app.js`가 실행되지 않아 페이지 전체가 부팅 실패했다. standalone 에디터는 `StaticFiles(directory=ROOT)`로 폴더 전체를 서빙해서 영향이 없었고, 그래서 standalone QA로는 잡히지 않았다.
  - 수정: `EDITOR_LIB_FILES`에 `selection.js` 추가. 근본 재발 방지로 `test_editor_lib_serves_every_imported_module` 추가 — `tools/mask_editor/*.js`의 `from './x.js'`를 파싱해 전이 의존 모듈까지 `/edit/lib/{name}` 200인지 검사한다. 수정 전 상태에서 이 테스트가 `['selection.js']`로 실패하는 것을 확인했다.
  - `AGENTS.md` Browser QA 절에 “에디터 변경 배포 후 실제 `/edit/{id}`에서 import하는 모든 `/edit/lib/*.js` 200 + 콘솔 무에러 확인” 규칙 추가.
  - 검증: 로컬 job 모드 CDP — editor booted, 속성 select 14개(`top_garment=tee`, `inner_top=none`, `sleeve_len=short`), 아틀라스 448×448에 108,817 픽셀, 3D canvas 1개, 실패 요청 0, 콘솔 예외 0. 스크린샷 `out/theme/120-editor-recovered.png`.

- 2026-11-28 (개발자 에디터도 같은 속성 패널, `feat/shared-attribute-panel`): standalone 개발자 에디터의 UI를 유저 에디터와 같은 `스킨 속성` 패널로 통일했다.
  - `tools/mask_editor/panel.js`(신규): `ATTR_LABELS`/`ATTR_TEXT`/`ATTR_GROUPS`/`ATTR_FIELDS`/`attrText`/`hairWarning`/`HAT_DEFAULT`와 `buildAttributesPanel(opts)`. DOM·사진 diff 배지·busy 상태만 담당하고, 저장은 각 에디터가 `apply(body, label, meta)` 훅으로 주입한다. `body`는 `{attributes}`, `{reset:true}`, `{reset_attributes:[key]}` 셋.
  - job 모드: `buildJobAttributesPanel`이 이 패널의 얇은 어댑터가 되어 `/attributes` + `index`를 호출하고, `hat_mask` 병합·revision/override 갱신·`/preview`(`skin`) 적용·마스크 대상 동기화를 그대로 유지.
  - standalone: `addStandalonePanels()`가 `개발자 옵션` 줄(model, 프리셋 4개)과 공유 패널을 붙인다. 값 변경은 `state.combo` + `saveCombo()` + `schedulePreview()`로 즉시 반영되고, `↩`/`사진 추정값으로`는 사진 추정값으로 되돌린다.
  - 옛 `조합 미리보기 (16 keys)`와 `마스크 편집 대상 (14 keys)` 2단 그리드는 standalone에서도 숨김(공유 패널로 대체). 프리셋·model·Draft/Production 소스·`이 값만 seed로`는 계속 사용 가능.
  - `/api/defaults`에 `photo_combo` 추가(업로드 사진/픽스처 기준), `EDITOR_LIB_FILES`에 `panel.js` 추가. 같은 실수 방지를 위해 기존 `test_editor_lib_serves_every_imported_module`이 전이 import를 검사한다.
  - 테스트: `panel.test.mjs` 5개(그룹/필드 중복 없음, 한국어 라벨, 헤어 경고, 모자 기본색) + pytest 래퍼. CDP: standalone — 개발자 옵션 줄·프리셋 4·model 2·속성 14행·`사진과 다른 속성 N개`·행 `↩` 동작·옛 패널 hidden. job 모드 — 속성 14행, 개발자 옵션 미노출, 아틀라스 108,817px·3D canvas 1, `머리 스타일 저장됨 · revision 1`, 실패 요청/콘솔 예외 0. `pytest -q` → **834 passed**.
  - 스크린샷: `out/theme/121-dev-standalone-panel.png`, `122-dev-standalone-reset.png`, `123-job-shared-panel.png`.
  - 리스크: standalone의 “사진 추정값” 기준은 현재 시드 베이스(업로드 사진 분류, 없으면 픽스처)다. job 모드 동작·API·저장 위치는 변경 없음.

- 2026-11-28 (hair_length medium 시드 버그, `fix/hair-mask-medium-seed`): `hair_length.medium` 시드가 `bob`(몸통 드레이프 0)으로 만들어져 **모든 긴 스타일이 medium에서 몸통 0행**으로 렌더링되던 버그를 수정했다.
  - 원인: `LENGTH_STYLE["medium"] = "bob"` → 시드 body가 전부 0인 그리드로 저장됨. `render._combine_mask_grids`가 style ∩ length로 AND하기 때문에 `long_straight ∩ medium = ∅` → 드레이프 소실. 프로덕션은 hair 마스크 자체가 없어 2행이 나와 draft와 불일치.
  - 수정: `LENGTH_STYLE["medium"] = "long_straight"` (이미 `long`/`very_long`이 쓰던 스타일). 길이 캡(`style_drape`)이 2행을 만들고 절차적 렌더와 일치.
  - 테스트: `tests/test_attribute_masks.py` 3개 추가 — ① 드레이프 가능한 시드 스타일인지 ② medium이 실제로 2행인지 ③ **8스타일 × 4길이 전부 마스크 유무와 무관하게 같은 몸통 깊이**인지. 수정 전 3개 모두 실패, 후 통과. `tests/test_mask_editor.py`의 medium 기대값 2건 갱신.
  - A/B: long_straight/long_wavy/curly + medium **0 → 2행**, 나머지 조합 불변(bob/ponytail/short/pixie/bun은 전 길이 0). 24개 조합 prod/draft 완전 일치 확인.
  - 로컬 draft 재시드 완료(`hair_length.medium`만), `hair_style.bob` 수정은 보존. 백업: `attribute_masks.before-hair-reseed2.json`.
  - `pytest -q` → **837 passed in 194.18s**.
  - 리스크: 이전에 저장된 draft는 여전히 0인 medium 마스크를 들고 있으므로 해당 값은 `사진 추정값으로`로 재시드해야 한다. 프로덕션 자산은 아직 hair 마스크가 없어 영향 없음(반영 전에 고쳐야 했던 케이스).

- 2026-11-28 (헤어 마스크 책임 분리, `feat/hair-mask-split`): `hair_style.*`은 머리 실루엣, `hair_length.*`는 몸통 드레이프+목덜미만 담당하도록 시드를 분리했다. 사진 시트에서 draft 마스크가 84개 몸통 셀 중 63개를 production과 다르게 만들던 문제(short만 일치)를 고쳤다.
  - 원인: 두 키 모두 머리+몸통 전체 실루엣을 담았고 style은 very_long 기준이었다. 렌더가 AND하므로 style 마스크가 모든 길이에서 허리까지의 케이프를 복원했고, job 레이어가 빈 면을 0으로 패딩해 모든 항목이 "편집됨"으로 보였다.
  - 수정: `_seed_hair`에서 style은 `head.top/front/left/right/back`, length는 `body.*`+`head.bottom`(목덜미)만 저장. 드레이프 없는 스타일만 몸통에 0 그리드를 써서 어떤 길이와 AND해도 잘리게 함. `_normalize_key(fill_missing=False)`, `_zero_body_back_hair`(면 삭제), `backend/jobs._normalized`, `tools/mask_editor._defaults`도 같은 규칙 적용.
  - 검증: 8스타일×4길이에서 마스크 유무의 몸통 footprint와 렌더 깊이가 동일(fixture + 대표 사진 7장). 남은 픽셀 차이는 채널당 ≤16으로, 마스크 셀이 참조 스트랜드 음영 대신 단색으로 다시 칠해지는 기존 동작(`apply_head_masks`)이며 이번 변경 전에도 동일했다.
  - 도구: `scripts/render_photo_sheet.py` 추가 — 사진별 torso front+back을 production/draft로 나란히 렌더하고 셀별 최대 채널 차이를 표기. `out/theme/125`(수정 전), `127`(수정 후).
  - 테스트: `tests/test_attribute_masks.py`에 책임 분리·footprint 동일성 테스트 추가, `tests/test_mask_editor.py` 기대값 갱신(job 쪽 `_normalized` 회귀 포함). `pytest -q` → **839 passed in 193.93s**.
  - 리스크: hair 마스크 의미가 바뀌므로 기존 draft는 재시드해야 한다(로컬 완료). 프로덕션에는 아직 hair 마스크가 없어 영향 없음.

- 2026-11-28 (헤어 마스크 프로덕션 반영, `feat/publish-hair-masks`): 개발자 에디터의 선택 publish로 헤어 마스크 12키를 프로덕션 asset에 반영했다(5 → 17키). bob 스타일 수정 포함.
  - **함정 발견/복구**: 편집한 두 키(`hair_style.bob`, `hair_length.medium`)만 반영하면 `hair_length` 마스크가 짝이 되는 `hair_style` 클립 없이 남아 드레이프가 없는 스타일(ponytail/short/bun)의 medium이 4 → 14셀로 늘어난다. 즉시 백업으로 롤백하고 헤어 12키 전체를 반영했다. **헤어 마스크는 세트로만 배포해야 한다.**
  - draft의 `hood.*`/`headwear.*` 5키는 전부 0으로 비어 있다(에디터가 시드하지 않음). 그대로 반영하면 후드가 지워지므로 선택 publish에서 제외해야 한다.
  - 검증: 반영 후 `scripts/render_photo_sheet.py --asset assets/attribute_masks.json` → production vs draft **최대 채널 차이 0**, 7장 사진 × 3스타일 × 4길이 전부 일치(`out/theme/129-prod-published.png`). 후드/모자 마스크 셀 수 불변(hood.up head.front 8, hood.down L2 head.back 16, headwear.cap head.front 8). 드레이프: long_straight 4/14/30/46, bob 10/10/10/10(수정 반영), no-drape 스타일 4/4/4/4. `pytest -q` → **839 passed in 255.61s**.
  - 백업: `out/mask_editor/backup/attribute_masks.20261128T115746644368Z.json`(반영 직전), `…20261122T130242325251Z.json`(원본 5키).

- 2026-11-28 (턱/목덜미 마스크가 실제로 그려지게, `fix/nape-length-owned`): "에디터에서 턱(head.bottom)에 머리카락을 칠해도 미리보기에 안 나온다"의 진짜 원인 두 개를 고쳤다. **직접 그리지는 않았고, 그릴 수 있게만 만들었다.**
  - **정정**: 직전 세션에서 "프로덕션에 bob의 0짜리 턱 마스크가 올라가 있다"고 진단했는데 **틀렸다**. 배포 클론과 `HEAD` 모두 8개 스타일 전부 `head.bottom`이 `ABSENT`다. 0은 **로컬 asset이 오염된 결과**였다(105KB → 288KB, 후드/모자 마스크까지 0으로 덮임). 로컬 asset을 `HEAD`에서 재구성하고 의도한 1px bob 수정만 다시 적용했다(`hair_style.bob.L1.head.front[7][6]` 1→0, 전체 diff 1줄).
  - **버그 1 (렌더)**: 옛 draft에는 `hair_style.bob.head.bottom` 0 그리드가 남아 있었다. style ∩ length를 AND하므로 `0 ∩ anything = 0` → `hair_length.*`에 턱을 다 칠해도 **0/64셀**. 수정: `render._hair_mask_grid`가 `head.bottom`을 length 소유로 보고 style 그리드를 무시(2018 L2 폴백 경로 포함). 이제 낡은 데이터가 길이 편집을 거부하지 못한다.
  - **버그 2 (발행)**: standalone 에디터는 모든 값을 시드하므로 draft에 손대지 않은 키의 **전부-0 스텁**이 들어 있다. 이게 "changed"로 보이고 publish 다이얼로그에서 기본 체크되어 **후드/모자를 지웠다**. 수정: `mask_publish._is_empty_stub` + `merge_masks` 가 실 마스크를 스텁으로 덮으려 하면 `ValueError`. 스텁 판정은 "비었고 + 프로덕션에 없던 면을 패딩함"이라 의도적 초기화는 여전히 가능. 실제 사고 데이터로 재현해 차단 확인.
  - **검증**: `hair_length.*`에 턱 8행을 칠하면 8스타일 × 4길이 전부 **64/64셀**. 배포 asset 그대로면 턱은 unmasked 렌더와 **완전히 동일**(회귀 없음). 신규 테스트 `test_stale_style_nape_does_not_block_the_length_nape`(수정 전 0/64로 실패), `test_merge_refuses_to_publish_an_empty_stub_over_a_real_mask`.
  - draft 정리: `hair_style.bob.L1.head.bottom` 제거(백업 `out/mask_editor/attribute_masks.before-napstub-clean.json`).

- 2026-11-28 (프로덕션 반영 다이얼로그 + 턱 안내, `fix/publish-stub-dialog`): "턱에 칠해도 3D/아틀라스에 안 보이고, 반영하면 스텁 오류" 두 증상을 고쳤다.
  - **반영 실패 원인**: `_seed_for`가 `hood.*`/`headwear.*`/`hood_fit.*`/`beard.*`/`top_garment.*` 등 40여 키에 `{}`를 돌려주고, `_defaults`의 `_normalize_key(fill_missing=True)`가 34개 면을 전부 0으로 패딩한다. 이 자리표시자가 프로덕션 실마스크와 달라 "changed"로 잡히고 다이얼로그가 **기본 체크**했다. 어제 넣은 merge 가드가 이를 거부해 발행이 실패한 것 — 즉 가드는 정상, 선택 UI가 문제였다. **기본 콤보가 후드티인 것과는 무관**.
  - 수정: `mask_publish.stub_keys`/`is_empty_stub`(공개) 추가. 스텁 = 전부 0 **이면서** 프로덕션이 정의하지 않은 면을 패딩한 것 → 의도적 초기화는 실제 편집으로 유지. `/api/publish/diff`가 스텁을 `diff.changed`에서 빼고 `stubs`로 분리, 다이얼로그는 체크 해제 + `시드 없음` 배지(의도적 삭제는 여전히 선택 가능). merge 가드는 백스톱으로 유지.
  - **턱 안내**: `head.bottom`은 length 소유라 style 사본은 렌더가 버린다. 저장된 draft에서 `hair_style.bob`에 8셀을 칠해도 렌더 차이 **0픽셀**이었다(아틀라스만 거짓 표시). 이제 `hair_style.*` + `head.bottom` 선택 시 금색 배너 + `hair_length로 전환` 버튼(`syncNapeHint`). QA로 4가지 상태 검증(style+nape 표시 / length+nape 숨김 / style+다른면 숨김 / 버튼 클릭 시 hair_length로 이동).
  - 검증: `pytest -q` → **847 passed in 253.48s**. JS `node --test` 3파일 19 pass. 라이브 `/api/publish/diff` → `changed=[hair_style.bob]`, `stubs` 15개. 스크린샷 `out/theme/130-nape-hint.png`.
  - draft 정리: `hair_style.bob.head.bottom` 8셀 제거(버려지던 값), bob 엔트리를 배포본과 동기화(1px 수정 유지). 백업 `out/mask_editor/attribute_masks.before-nape-style-clean.json`.
  - 한계: 아틀라스는 여전히 원본 마스크를 그린다(AND 결과·`bottom_row` 반영은 범위에서 제외). 대신 배너로 "여기 칠한 값은 반영 안 됨"을 명시한다.
  - 배포: 러너 `skinmaker-home`이 **offline**이라 GitHub Actions 배포(run `46151119539`)가 시작 직후 `cancelled`로 실패했다. 릴리스 클론은 이미 `71d434c`였으므로 호스트에서 `./scripts/deploy.sh`로 수동 배포 → 847 passed, 재시작 22:53:23 KST, health 200, `/edit/lib/*` 5개 전부 200. **러너가 offline이면 자동 배포가 조용히 취소된다** — 배포 후 `gh run list`로 conclusion을 확인할 것.
  - 최종 확인: 프로덕션 에디터 `/api/publish/diff` → `changed=[]`, `stubs=15` (기본 선택 없음). `hair_length.long` 턱 8행을 칠하고 실제 `/api/preview`를 렌더 → **64/64셀**.

- 2026-11-29 (턱 배너 가시성 + 테스트 격리 버그, `fix/nape-banner-visible`): 사용자가 아틀라스에서 턱을 칠해 `프로덕션에 반영`까지 했지만 렌더 효과가 0이었다. **내 진단이 틀렸고 사용자 말이 맞았다 — 3D에서 칠한 게 아니라 아틀라스에서 칠했는데 배너를 못 본 것.**
  - **원인 1 (가시성)**: 배너가 사이드바 맨 아래(`top=1457px`, 뷰포트 900px)라 **화면 밖**이었다. 경고를 만들고 경고를 못 보게 만든 셈. 수정: 뷰어 패널 안 절대배치 오버레이로 이동 → `top=764, bottom=872`(900px 뷰포트), 스크롤 없이 보임. `paintFaceCell`(3D 경로)에도 `noteNapePaint`/`syncNapeHint` 추가(아틀라스 경로만 커버돼 있었음). 배치 회귀 테스트 추가.
  - **원인 2 (테스트 무력화)**: `tests/conftest.py`의 autouse fixture가 `load_masks`를 hood/headwear/hood_fit만 남기도록 감싼다. 그래서 `test_production_asset_has_no_style_owned_nape`가 **빈 dict를 검사하고 통과**했다(pytest PASSED / 직접 호출 FAILED). 어제 "가드 추가"가 실제로 작동하지 않았던 이유. 수정: `conftest.use_real_attribute_masks()` opt-out 추가, 해당 테스트가 호출 + hair 키 존재를 assert(공허 통과 방지). 나쁜 payload를 주입해 실제로 실패하는 것 확인.
  - **자산 정리**: 발행된 `hair_style.bob` 턱 8셀은 렌더 효과 0(24/64 → 24/64 동일)이라 폐기하고, 같은 발행에 되돌아갔던 1px bob 수정(`head.front[7][6]=0`)을 복구했다. `git checkout -- assets/` 로 HEAD 상태 복원(HEAD가 이미 올바름). draft도 재동기화(백업 `out/mask_editor/attribute_masks.before-resync2.json`).
  - 검증: `pytest -q` → **848 passed in 212.46s**. 브라우저 QA(1440×900): 배너 `onScreen: true`, 콘솔 에러 0, 전환 버튼 동작. `/api/publish/diff` → `changed=[]`, `stubs=15`.
  - 교훈: **경고 UI는 뷰포트 안에 있어야 한다.** 스크린샷을 큰 뷰포트로 찍고 스크롤해서 확인한 것이 착시였다 — 실제 사용 뷰포트(900px)로 측정해야 했다.

- 2026-11-29 (헤어 마스크 편집 반영, `feat/hair-mask-edits`): 개발자 에디터의 헤어 마스크 수정을 프로덕션에 반영·배포했다. 사용자가 "모든 수정은 내 의도대로 한 것"이라 확인.
  - 내용: `hair_length.medium/long/very_long`의 몸통 드레이프 강화(`body.front` L1/L2), `hair_style.long_straight/long_wavy`에 **몸통 마스크 신규**(0→44/40 L1, 0→50/24 L2), `bob/bun/curly/ponytail/long_*`의 머리 좌우 +5 및 front 증가.
  - **의도적 동작 변화 2가지 (배포 전 확인받음)**: (1) style이 몸통 드레이프를 갖게 되어 `long_straight+short`가 0→44셀. 즉 "긴 스타일 + 짧은 길이"가 이제 짧게 안 보인다. (2) `long_wavy+very_long`=40으로 `+long`(40) 이하 — style이 상한을 걸어 very_long 단조 증가가 깨진다.
  - 정리: `hair_style.bob`의 0셀 `head.bottom`(렌더가 style 사본을 무시하므로 무효) 제거, approval sha 재계산. draft도 동기화(백업 `out/mask_editor/attribute_masks.before-bob-clean-2.json`) → publish diff `changed=[]`.
  - 검증: `pytest -q` → **848 passed in 196.72s**. 배포 후 라이브 자산으로 드레이프 측정(bob 6/6/6/6, long_straight 44/24/42/44, long_wavy 40/22/40/40, curly 0/24/47/60), approval sha 일치, style nape 없음.
  - 배포: PR #157, 머지 `2221e8c`, run `46245462933` **success**, 재시작 18:06:15 KST, health 200.
  - 시각 자료: `out/theme/131-hair-publish-verify.png` (OLD | NEW, 5스타일 × 4길이).

## Two named deploy paths (2026-11-29)

Production only deploys from `master`; the release clone runs
`scripts/deploy.sh`. Two shortcuts now have names so a request is unambiguous.

| request | what runs | time |
|---|---|---|
| **"빠른 배포"** | mask test → commit → PR → `--admin` merge → `deploy.sh --skip-tests` | ~1 min |
| **"마스크만 배포"** | same, but `deploy.sh --masks-only` (asserts assets-only) | ~30 s |

`--filter`-free detail:

- `--skip-tests` skips **only** `pytest`. `npm ci/lint/build` always run.
- `--masks-only` skips pip, the frontend build and pytest. It refuses unless the
  tree since the last **recorded frontend build** differs only in `assets/`
  (plus `deploy.sh`). A full deploy writes that commit to
  `.frontend-build-commit`, which is gitignored.
- Comparing against a recorded build commit (not against the pull) closes a hole:
  re-running the deploy with nothing to pull used to see "0 commits" and skip a
  rebuild that was actually needed.
- Both guards were exercised in a scratch repo: assets-only passes; a frontend
  change is refused, including on a repeat run with nothing to pull; a missing
  build record is refused; a full mock deploy records the new commit.

Never use file copying (`cp` into the release clone) as a "fast" path: the next
`git pull --ff-only` reverts it.

## Deploy timings, measured (2026-11-29)

A "fast deploy" was promised at ~1 min and actually took several minutes. The
bottleneck was measured, not guessed:

| step | time |
|---|---|
| `npm ci` | 3.0s |
| `npm run lint` | 2.2s |
| `npm run build` | 0.9s |
| `pip install -q` | 0.5s |
| `systemctl restart` | 0.15s |
| **`pytest -q`** | **230s** |

The frontend is ~6s in total; **pytest is the whole cost**. So `--skip-tests`
only saves those 230s, and a "fast deploy" is still 3-4 minutes, not one. The
earlier "~1 min" figure counted neither pytest nor CI.

Two more costs were mine, not the pipeline's: I waited with fixed `sleep 200` /
`sleep 290` between checks (CI finishes in ~120s, deploys in ~200s), and merging
a PR triggers the automatic deploy, so a manual `--masks-only` on top of it
queued a second run. Poll with `gh run watch --exit-status`, not a guessed sleep.

### Automatic path selection (this fixes the mask case)

The deploy workflow now runs `deploy.sh --auto`. After the pull it checks whether
the new commits touch anything but `assets/` (and `deploy.sh`):

- assets only -> `--masks-only`: roughly **30s**, no pip, no build, no pytest
- anything else -> the normal full deploy

If the auto decision picks the fast path but `--masks-only`'s own guard refuses
(no recorded frontend build, stale build, missing `dist`), auto **falls back to a
full deploy** instead of failing the CI job. Verified in a scratch repo: assets
only fast-paths; a frontend change takes the full path; a missing build record
starts on the fast path and falls back before skipping anything.

`--skip-tests` and `--masks-only` remain available for manual use.

### Bootstrap gotcha: the runner reads deploy.sh before pulling it

The workflow calls `$release/scripts/deploy.sh --auto`, but that file is only
updated by the deploy itself. So the first run after changing the script ran the
**old** script, which rejected the unknown flag (`usage: ... exit code 2`) and
left the release clone on the previous commit. A manual full deploy was needed to
bootstrap.

Rule: if a change touches `scripts/deploy.sh` or the flags the workflow passes,
run one manual `./scripts/deploy.sh` on the host after merging. From then on the
automatic path picks up the new behaviour.

### Empty mask faces are NOT removable

There are 21 all-zero faces in the hair masks (`hair_style.short.L1.body.front`
and friends). They look like padding, but they mean **"clip all"**, not "no
constraint": removing them makes the mask unconstrained, so the length mask takes
over. Measured — stripping them changed **24 of 32** style x length renders.
Leave them, and judge a mask by its rendered output, not by its cell count.
