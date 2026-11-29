"""Render the showcase page to docs/img/ with Playwright.

The Plotly CDN request is routed to the copy bundled in the installed plotly
package, so screenshots render identically with no network access and cannot be
broken by a CDN hiccup.

Usage:  python scripts/screenshots.py [--keep-browser-download]

Needs a browser. It tries the installed Chrome first and falls back to
Playwright's Chromium, which you may need to fetch once:
    python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "index.html"
IMG = ROOT / "docs" / "img"

SHOTS = [
    ("dashboard-hero.png", 1200, 1500, "light", (0, 0, 1200, 1060)),
    ("dashboard-hero-dark.png", 1200, 1500, "dark", (0, 0, 1200, 1060)),
    ("dashboard-charts.png", 1200, 2400, "light", None),
    ("dashboard-mobile.png", 390, 1400, "light", None),
]


def plotly_bundle() -> Path | None:
    try:
        import plotly

        candidate = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
        return candidate if candidate.exists() else None
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("ERROR   playwright is not installed. Run: python -m pip install -r requirements-dev.txt")
        return 1

    if not PAGE.exists():
        print(f"ERROR   {PAGE} missing")
        return 1
    if not (ROOT / "docs" / "data.js").exists():
        print("ERROR   docs/data.js missing. Run: python scripts/build_site_data.py")
        return 1

    bundle = plotly_bundle()
    if bundle:
        print(f"ok      routing the Plotly CDN to {bundle.name} from the installed plotly package")
    else:
        print("note    plotly package copy not found; the page will fetch Plotly from the CDN")

    IMG.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as play:
        browser = None
        for channel in ("chrome", "msedge", None):
            try:
                browser = play.chromium.launch(channel=channel) if channel else play.chromium.launch()
                print(f"ok      using {channel or 'bundled chromium'}")
                break
            except Exception:
                continue
        if browser is None:
            print("ERROR   no browser available. Run: python -m playwright install chromium")
            return 1

        for name, width, height, scheme, clip in SHOTS:
            context = browser.new_context(
                viewport={"width": width, "height": height},
                color_scheme=scheme,
                device_scale_factor=2,
            )
            page = context.new_page()
            if bundle:
                page.route(
                    "**/cdn.plot.ly/**",
                    lambda route: route.fulfill(
                        status=200, content_type="application/javascript", body=bundle.read_text(encoding="utf-8")
                    ),
                )
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(PAGE.as_uri(), wait_until="load")
            page.wait_for_function("window.DATA && document.querySelectorAll('.js-plotly-plot').length >= 2", timeout=30000)
            page.wait_for_timeout(900)
            if errors:
                print(f"ERROR   page raised: {errors[0][:300]}")
                return 1
            target = IMG / name
            page.screenshot(path=str(target), clip={"x": clip[0], "y": clip[1], "width": clip[2], "height": clip[3]}
                            if clip else None, full_page=clip is None)
            size_kb = target.stat().st_size / 1024
            print(f"ok      {name:<26} {width}px {scheme:<5} {size_kb:7.0f} KB")
            context.close()
        browser.close()

    print(f"\nwrote {len(SHOTS)} images to {IMG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
