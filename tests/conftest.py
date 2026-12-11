"""Test fixture: the production attribute-mask asset is user-owned.

Shape tests must not silently change when the user promotes new masks from the
editor. Keep the legacy head masks (hood/headwear/hood_fit) for the renderer
tests; new-key mask behavior is covered by explicit ``mask_override`` tests.
The promoted production asset is still exercised by production_status tests.
"""
from __future__ import annotations

import pytest

from skinmaker import attribute_masks as AM
from backend import app as backend_app
from backend import stats as conversion_stats

_REAL_LOAD_MASKS = AM.load_masks
_HEAD_PREFIXES = ("hood.", "headwear.", "hood_fit.")

# Set to True by a test that must inspect the real committed asset (e.g. the
# hair-mask invariants). The default keeps shape tests stable when the user
# promotes new masks, but that same filter made the hair-mask guards read an
# empty dict and pass vacuously — a real bug slipped through that way.
# Tests that do this should call ``use_real_attribute_masks()``.
_real_asset_requested = False


def use_real_attribute_masks():
    """Let this test see the real production asset instead of the head-only view."""
    global _real_asset_requested
    _real_asset_requested = True


@pytest.fixture(autouse=True)
def _reset_real_asset_request():
    global _real_asset_requested
    _real_asset_requested = False
    yield
    _real_asset_requested = False


@pytest.fixture(autouse=True)
def _disable_rate_limit(monkeypatch):
    # The full suite issues >6 generate requests within a minute; the public
    # 6/min guard is production behavior, not a test invariant.
    monkeypatch.setattr(backend_app._rate_limiter, "limit", 0)


@pytest.fixture(autouse=True)
def _isolate_production_attribute_masks(monkeypatch):
    def _load(path=None):
        masks = _REAL_LOAD_MASKS(path)
        if _real_asset_requested:
            return masks
        return {k: v for k, v in masks.items() if k.startswith(_HEAD_PREFIXES)}

    monkeypatch.setattr(AM, "load_masks", _load)


@pytest.fixture(autouse=True)
def _isolate_community_store(tmp_path, monkeypatch):
    """No test may touch the real community database or item files."""
    from backend.community import db as community_db
    from backend.community import routes as community_routes
    monkeypatch.setattr(community_db, "DATA_DIR", tmp_path / "community")
    monkeypatch.setattr(community_routes._action_limiter, "limit", 0)
    community_routes._THUMBS.clear()
    for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SKINMAKER_PUBLIC_URL",
                 "SKINMAKER_ADMIN_EMAILS", "SKINMAKER_DEV_LOGIN"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _isolate_conversion_stats(tmp_path, monkeypatch):
    """Deploy tests must never write fake conversions into production stats."""
    monkeypatch.setattr(conversion_stats, "STATS_DIR", tmp_path / "stats")
    monkeypatch.setattr(conversion_stats, "STATS_PATH", tmp_path / "stats" / "daily.json")
