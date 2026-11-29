"""Download the engine-relevant chapters of the FAA powerplant handbook.

FAA-H-8083-32B, Aviation Maintenance Technician Handbook - Powerplant (2023), is
a work of the US government and in the public domain. The FAA publishes it as
one PDF per chapter. Four chapters cover what a condition-monitoring copilot
needs; the rest (propellers, ignition, light-sport engines) are left out.

The PDFs are not committed. The chunk index built from them is, so a clone does
not need to reach faa.gov. Checksums of whatever was downloaded are recorded in
data/corpus/manifest.json so the index can always be traced to its input.

Usage:  python scripts/fetch_manuals.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = ROOT / "data" / "manuals_pdf"
MANIFEST = ROOT / "data" / "corpus" / "manifest.json"

DOC_ID = "FAA-H-8083-32B"
DOC_TITLE = "FAA Aviation Maintenance Technician Handbook - Powerplant (2023)"
BASE = "https://www.faa.gov/sites/faa.gov/files/"

# chapter number -> (file name on faa.gov, why this chapter is in the corpus)
CHAPTERS = {
    "1": ("03_amtp_ch1.pdf", "Aircraft engines, including turbine engine theory and construction"),
    "6": ("08_amtp_ch6.pdf", "Lubrication and cooling systems"),
    "8": ("10_amtp_ch8.pdf", "Engine removal and replacement"),
    "10": ("12_amtp_ch10_0.pdf", "Engine maintenance, inspection and operation"),
}

USER_AGENT = "turbofan-maintenance-copilot (portfolio project; public-domain FAA handbook)"


def download(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        content_type = response.headers.get("Content-Type", "")
        if "pdf" not in content_type.lower():
            raise RuntimeError(f"{url} returned {content_type!r}, not a PDF")
        target.write_bytes(response.read())


def main() -> int:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"doc_id": DOC_ID, "doc_title": DOC_TITLE, "source_base_url": BASE, "chapters": {}}
    for chapter, (name, why) in CHAPTERS.items():
        target = PDF_DIR / name
        if not target.exists():
            print(f"get     chapter {chapter}: {name}")
            try:
                download(BASE + name, target)
            except Exception as exc:  # the FAA site is the one thing here we do not control
                target.unlink(missing_ok=True)
                print(f"ERROR   chapter {chapter} failed: {exc}")
                print("        The committed chunk index still works; re-run this later to rebuild it.")
                return 1
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        manifest["chapters"][chapter] = {
            "file": name,
            "covers": why,
            "sha256": digest,
            "bytes": target.stat().st_size,
        }
        print(f"ok      chapter {chapter}  {target.stat().st_size / 1e6:5.1f} MB  {digest[:12]}")

    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {MANIFEST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
