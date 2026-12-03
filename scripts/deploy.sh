#!/usr/bin/env bash
# Deploy the current master on the home host.
#
#   ./scripts/deploy.sh                 # pull, install, build, smoke tests, restart
#   ./scripts/deploy.sh --full-tests    # same, with the whole pytest suite (~4 min)
#   ./scripts/deploy.sh --skip-tests    # emergency hotfix
#   ./scripts/deploy.sh --no-pull       # deploy the current checkout
#   ./scripts/deploy.sh --masks-only    # static files only: pull, restart, health
#   ./scripts/deploy.sh --auto          # what CI uses: --masks-only when the
#                                       # pull touches only static files,
#                                       # otherwise a normal deploy
#
# "Static" = files the running app reads from disk with no install, build or
# test step: assets/ (masks), tools/mask_editor/ (the editor is served from
# there), docs/, tests/ (never run in production) and Markdown.
#
# --masks-only skips pip, the frontend build and pytest, so it is only safe when
# nothing else changed. It refuses to run otherwise, because a skipped frontend
# build would keep serving the previous frontend/dist.
#
# Tests: CI already ran the whole suite on the PR, so a deploy runs only the
# smoke set (the mask-asset invariants, ~5 s) plus the health check. The full
# suite here took 240 s of a 260 s deploy and repeated what CI had just passed.
set -euo pipefail

case "$(uname -s 2>/dev/null || echo unknown)" in
  MINGW*|MSYS*|CYGWIN*)
    echo "deploy.sh runs on the Linux host only; open a PR from Windows instead." >&2
    exit 1
    ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKIP_TESTS=0
FULL_TESTS=0
NO_PULL=0
MASKS_ONLY=0
AUTO=0
for arg in "$@"; do
  case "$arg" in
    --skip-tests) SKIP_TESTS=1 ;;
    --full-tests) FULL_TESTS=1 ;;
    --no-pull) NO_PULL=1 ;;
    --masks-only) MASKS_ONLY=1; SKIP_TESTS=1 ;;
    --auto) AUTO=1 ;;
    *) echo "usage: $0 [--skip-tests] [--full-tests] [--no-pull] [--masks-only] [--auto]" >&2; exit 2 ;;
  esac
done

# Paths a static-only deploy may skip install/build/test for (see header).
STATIC_EXCLUDES=(
  ':(exclude)assets'
  ':(exclude)scripts/deploy.sh'
  ':(exclude)tools/mask_editor'
  ':(exclude)docs'
  ':(exclude)tests'
  ':(exclude,glob)**/*.md'
)

cd "$ROOT"
branch="$(git rev-parse --abbrev-ref HEAD)"
if [ "$branch" != "master" ]; then
  echo "refusing to deploy branch '$branch' (expected master)" >&2
  exit 1
fi
if [ ! -f "$ROOT/.env" ]; then
  echo "missing .env — copy .env.example and add GEMINI_API_KEY" >&2
  exit 1
fi
chmod 600 "$ROOT/.env"

# The release clone always sits on the deployed commit, so HEAD before the pull
# is the previously deployed one. --masks-only uses that as its diff base.
BASE_COMMIT="$(git rev-parse HEAD)"

if [ "$NO_PULL" = 0 ]; then
  git pull --ff-only
fi

# --auto (what CI uses): take the fast path only when the commits we just pulled
# touch nothing but assets/ and deploy.sh. Anything else needs the frontend build
# and the test suite, so fall through to a normal deploy.
if [ "$AUTO" = 1 ]; then
  if [ "$NO_PULL" = 1 ]; then
    echo "--auto compares against the pull, so drop --no-pull" >&2
    exit 1
  fi
  auto_changed="$(git diff --name-only "$BASE_COMMIT" HEAD -- . "${STATIC_EXCLUDES[@]}" || true)"
  if [ "$BASE_COMMIT" != "$(git rev-parse HEAD)" ] && [ -z "$auto_changed" ]; then
    echo "== auto: $(git rev-list --count "$BASE_COMMIT"..HEAD) commit(s), static files only -> --masks-only"
    MASKS_ONLY=1
    SKIP_TESTS=1
  else
    echo "== auto: code changed -> full deploy"
  fi
fi

# --masks-only skips the frontend build, so it is only safe when the frontend
# sources have not moved since the build that frontend/dist came from. Compare
# the working tree against the recorded build commit, not against the pull:
# re-running the deploy with nothing to pull must not skip a real rebuild.
if [ "$MASKS_ONLY" = 1 ]; then
  if [ "$NO_PULL" = 1 ]; then
    echo "--masks-only compares against the pull, so drop --no-pull" >&2
    exit 1
  fi
  built_commit=""
  if [ -f "$ROOT/.frontend-build-commit" ]; then
    built_commit="$(cat "$ROOT/.frontend-build-commit")"
  fi
  if [ -z "$built_commit" ] || ! git cat-file -e "$built_commit^{commit}" 2>/dev/null; then
    if [ "$AUTO" = 1 ]; then
      echo "== auto: no recorded frontend build -> full deploy"
      MASKS_ONLY=0
      SKIP_TESTS=0
    else
      echo "refusing --masks-only: no recorded frontend build commit." >&2
      echo "run ./scripts/deploy.sh once so the frontend is built and recorded." >&2
      exit 1
    fi
  fi
  offending=""
  if [ "$MASKS_ONLY" = 1 ]; then
    offending="$(git diff --name-only "$built_commit" HEAD -- . "${STATIC_EXCLUDES[@]}" || true)"
  fi
  if [ -n "$offending" ]; then
    if [ "$AUTO" = 1 ]; then
      echo "== auto: frontend moved since the last build -> full deploy"
      MASKS_ONLY=0
      SKIP_TESTS=0
    else
      echo "refusing --masks-only: changes since the last frontend build need a rebuild:" >&2
      printf '%s\n' "$offending" | sed 's/^/  /' >&2
      echo "re-run without --masks-only so the frontend is rebuilt." >&2
      exit 1
    fi
  fi
  if [ ! -s "$ROOT/frontend/dist/index.html" ]; then
    if [ "$AUTO" = 1 ]; then
      echo "== auto: no usable frontend build on disk -> full deploy"
      MASKS_ONLY=0
      SKIP_TESTS=0
    else
      echo "refusing --masks-only: frontend/dist is missing or empty" >&2
      echo "run ./scripts/deploy.sh once to rebuild it." >&2
      exit 1
    fi
  fi
  if [ "$MASKS_ONLY" = 1 ]; then
    echo "== masks-only: $(git rev-list --count "$built_commit"..HEAD) commit(s) since the frontend build, static files only"
  fi
fi

if [ "$MASKS_ONLY" = 0 ]; then
  echo "== python deps"
  "$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt"

  echo "== assets"
  if [ ! -s "$ROOT/assets/face_detection_yunet_2023mar.onnx" ]; then
    bash "$ROOT/scripts/fetch_assets.sh" --yunet-only
  fi
  if [ ! -s "$ROOT/out/models/schp-atr-18-int8-static.onnx" ]; then
    echo "warning: SCHP model missing; parsing will fall back to bands" >&2
  fi

  echo "== frontend"
  (
    cd "$ROOT/frontend"
    npm ci
    npm run lint
    npm run build
  )
  git rev-parse HEAD > "$ROOT/.frontend-build-commit"
fi

if [ "$SKIP_TESTS" = 0 ]; then
  if [ "$FULL_TESTS" = 1 ]; then
    echo "== tests (full suite)"
    "$ROOT/.venv/bin/python" -m pytest -q
  else
    echo "== tests (smoke; CI ran the full suite)"
    "$ROOT/.venv/bin/python" -m pytest -q tests/test_attribute_masks.py
  fi
fi

echo "== restart"
sudo systemctl restart skinmaker

for _ in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:8001/api/v1/health >/dev/null 2>&1; then
    curl -fsS http://127.0.0.1:8001/api/v1/health
    echo
    echo "deployed: https://skin.achijaser.date"
    exit 0
  fi
  sleep 1
done

echo "health check failed; see: journalctl -u skinmaker -n 80 --no-pager" >&2
exit 1
