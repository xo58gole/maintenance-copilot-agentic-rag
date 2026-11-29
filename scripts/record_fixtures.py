"""Record real RUL API responses so the evaluation is reproducible without project 03.

Needs the turbofan-rul-predictor API running (default http://127.0.0.1:8000).
The recorded files are committed; this script refuses to change one silently.

Usage:  python scripts/record_fixtures.py [--engines 1,31,...] [--force]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

from maintenance_copilot.config import settings
from maintenance_copilot.tools.rul import _live

ROOT = Path(__file__).resolve().parents[1]

# The engines the evaluation and the demo refer to. Engine 31 is the worked
# example in project 03's own README, so it is the one the showcase uses.
DEFAULT_ENGINES = [3, 8, 14, 16, 18, 24, 25, 31, 34, 42, 49, 55, 67, 68, 76, 82, 91, 100]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engines", default=",".join(str(e) for e in DEFAULT_ENGINES))
    parser.add_argument("--force", action="store_true", help="overwrite a fixture whose content changed")
    args = parser.parse_args()
    engines = [int(e) for e in args.engines.split(",") if e.strip()]

    settings.fixtures_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=60.0) as http:
        try:
            http.get(f"{settings.rul_api_url.rstrip('/')}/health").raise_for_status()
        except Exception as exc:
            print(f"ERROR   no RUL API at {settings.rul_api_url} ({type(exc).__name__}).")
            print("        Start project 03:  .\\run.ps1   (in the turbofan-rul-predictor repo)")
            return 1

        changed, written, skipped = [], 0, 0
        for engine in engines:
            try:
                payload = _live(engine, settings, http)
            except Exception as exc:
                print(f"ERROR   engine {engine}: {type(exc).__name__}")
                return 1
            path = settings.fixtures_dir / f"engine_{engine}.json"
            new = json.dumps(payload, indent=2, sort_keys=True)
            if path.exists() and path.read_text(encoding="utf-8") != new and not args.force:
                changed.append(engine)
                skipped += 1
                continue
            path.write_text(new, encoding="utf-8")
            written += 1
            p = payload["predict"]
            print(f"ok      engine {engine:>3}: rul {p['predicted_rul']:>6} cycles, risk {p['risk_level']}")

    if changed:
        print(f"\nWARNING  {len(changed)} fixture(s) differ from the recorded version: {changed}")
        print("         The model or the data changed. Re-run with --force to accept the new responses,")
        print("         then re-run the evaluation, because its expected facts may no longer hold.")
    print(f"\n{written} written, {skipped} left alone, in {settings.fixtures_dir.relative_to(ROOT)}")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
