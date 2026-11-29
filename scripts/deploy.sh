#!/usr/bin/env bash
# Deploy the current master on the home host.
#
#   ./scripts/deploy.sh                 # pull, install, build, test, restart
#   ./scripts/deploy.sh --skip-tests    # emergency hotfix
#   ./scripts/deploy.sh --no-pull       # deploy the current checkout
#   ./scripts/deploy.sh --masks-only    # assets/ only: pull, restart, health
#
# --masks-only skips pip, the frontend build and pytest, so it is only safe when
# nothing but produced assets changed. It refuses to run otherwise, because a
# skipped frontend build would keep serving the previous frontend/dist.
set -euo pipefail

case "$(uname -s 2>/dev/null || echo unknown)" in
  MINGW*|MSYS*|CYGWIN*)
    echo "deploy.sh runs on the Linux host only; open a PR from Windows instead." >&2
    exit 1
    ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKIP_TESTS=0
NO_PULL=0
MASKS_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --skip-tests) SKIP_TESTS=1 ;;
    --no-pull) NO_PULL=1 ;;
    --masks-only) MASKS_ONLY=1; SKIP_TESTS=1 ;;
    *) echo "usage: $0 [--skip-tests] [--no-pull] [--masks-only]" >&2; exit 2 ;;
  esac
done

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
    echo "refusing --masks-only: no recorded frontend build commit." >&2
    echo "run ./scripts/deploy.sh once so the frontend is built and recorded." >&2
    exit 1
  fi
  offending="$(git diff --name-only "$built_commit" HEAD -- . ':(exclude)assets' ':(exclude)scripts/deploy.sh' || true)"
  if [ -n "$offending" ]; then
    echo "refusing --masks-only: changes since the last frontend build need a rebuild:" >&2
    printf '%s\n' "$offending" | sed 's/^/  /' >&2
    echo "re-run without --masks-only so the frontend is rebuilt." >&2
    exit 1
  fi
  if [ ! -s "$ROOT/frontend/dist/index.html" ]; then
    echo "refusing --masks-only: frontend/dist is missing or empty" >&2
    echo "run ./scripts/deploy.sh once to rebuild it." >&2
    exit 1
  fi
  echo "== masks-only: $(git rev-list --count "$built_commit"..HEAD) commit(s) since the frontend build, assets only"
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
  echo "== tests"
  "$ROOT/.venv/bin/python" -m pytest -q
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
