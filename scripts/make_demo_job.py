"""Build the template job behind the web page's '스킨 에디터' button.

    .venv/bin/python scripts/make_demo_job.py out/people_photos_original/2/image138.jpeg

Runs the same pipeline as POST /api/v1/generate-skin (inspect -> classify ->
parse -> extract -> candidates) ONCE and writes assets/demo_job.json: the job
record minus its id and owner. A job record holds only derived data (measured
colours, attributes, noise seeds) - never the photo. POST /api/v1/jobs/demo
copies it into a new job for the visitor, so the button never runs the
pipeline. Needs the VLM transport from .env (one classification).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import backend.app as A  # noqa: E402
from backend import jobs as JOBS  # noqa: E402
from skinmaker import parsing as P  # noqa: E402

OUT = ROOT / "assets" / "demo_job.json"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo", type=Path)
    ap.add_argument("--model", default="classic", choices=("classic", "slim"))
    ap.add_argument("--noise", type=float, default=0.5)
    args = ap.parse_args(argv)

    photo = A.inspect(args.photo.read_bytes(), crop=None)
    if photo.rejected:
        print("no face in the photo", file=sys.stderr)
        return 1
    result = A.classify(photo, A.make_transport())
    result = asyncio.run(result) if asyncio.iscoroutine(result) else result
    if not result.ok:
        print(f"classification failed: {result.error}", file=sys.stderr)
        return 1
    seg = P.bottom_mask(photo.image) if P.parsing_on() else None
    observed = A.extract(photo, hair_bbox=result.hair_bbox_px, seg=seg, hair_overlay=True)
    candidates = A.build(observed, result, photo.degrade, model=args.model, noise_level=args.noise)
    if not candidates or not all(c.ok for c in candidates):
        print("render validation failed", file=sys.stderr)
        return 1
    # create_record writes into JOBS_DIR; build the same dict in a throwaway dir.
    JOBS.JOBS_DIR = ROOT / "out" / "demo_job_tmp"
    JOBS.JOBS_DIR.mkdir(parents=True, exist_ok=True)
    record = JOBS.create_record("demotemplate", "", observed, candidates, model=args.model,
                                noise_level=args.noise, degrade=tuple(photo.degrade))
    for k in ("id", "owner_hash"):
        record.pop(k, None)
    record["source"] = args.photo.name
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    attrs = result.attributes.values
    print(f"wrote {OUT.relative_to(ROOT)}: {len(candidates)} candidate(s); "
          f"{attrs.get('top_garment')}/{attrs.get('bottom_garment')}, hair {attrs.get('hair_style')}/{attrs.get('hair_length')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
