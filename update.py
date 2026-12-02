#!/usr/bin/env python3
"""
Refreshes the guide database. Run daily by .github/workflows/update.yml.

1. Clones the iptv-org/epg grabber at a pinned commit and grabs XMLTV for each site.
2. Builds one <code>.json.gz per country and index.json with tools/build_epg.py.

A site or country that fails does not stop the run. Its last good file stays in place, and the
app skips any file whose window has ended.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
GRABBER_DIR = WORK / "epg"
GUIDES = WORK / "guides"
GRABBER_REPO = "https://github.com/iptv-org/epg.git"
# Pinned so a grabber change cannot break the daily run without a deliberate update here.
GRABBER_COMMIT = "abb2b0b5a343a13e044e379c9b9615cb57311e98"

# Sites grabbed, in three groups, as the current database was built.
GRAB_GROUPS = [
    ["shahid.mbc.net", "osn.com", "rotana.net", "elcinema.com", "bein.com"],
    [
        "freeview.co.uk", "mytelly.co.uk", "web.magentatv.de", "chaines-tv.orange.fr",
        "tv-programme.telecablesat.fr", "tv.sfr.fr", "digiturk.com.tr", "dsmart.com.tr", "tvplus.com.tr",
    ],
    ["airtelxstream.in", "dishtv.in", "jiotv.com", "tataplay.com"],
]

# Single-country guides: every channel in them belongs to the country.
SINGLE_FILES = {
    "uk": ["freeview.co.uk", "mytelly.co.uk"],
    "de": ["web.magentatv.de"],
    "fr": ["chaines-tv.orange.fr", "tv-programme.telecablesat.fr", "tv.sfr.fr"],
    "tr": ["digiturk.com.tr", "dsmart.com.tr", "tvplus.com.tr"],
    "in": ["dishtv.in", "jiotv.com", "airtelxstream.in", "tataplay.com"],
}

# Multi-country guides: only the channels tagged with the country's code are kept.
REGIONAL_FILES = {
    "sa": ["osn.com", "shahid.mbc.net", "rotana.net"],
    "ae": ["osn.com", "shahid.mbc.net", "bein.com"],
    "eg": ["elcinema.com"],
}

# us comes from a URL inside build_epg.py (URL_SOURCES).
COUNTRIES = ["us", "uk", "de", "fr", "tr", "in", "sa", "ae", "eg"]


def run(args: list[str], cwd: Path | None = None) -> int:
    print("+ " + " ".join(args), flush=True)
    return subprocess.run(args, cwd=cwd).returncode


def ensure_grabber() -> bool:
    if not (GRABBER_DIR / "package.json").exists():
        GRABBER_DIR.mkdir(parents=True, exist_ok=True)
        if run(["git", "init", "-q", str(GRABBER_DIR)]) != 0:
            return False
        if run(["git", "-C", str(GRABBER_DIR), "remote", "add", "origin", GRABBER_REPO]) != 0:
            return False
    if run(["git", "-C", str(GRABBER_DIR), "fetch", "-q", "--depth", "1", "origin", GRABBER_COMMIT]) != 0:
        return False
    if run(["git", "-C", str(GRABBER_DIR), "checkout", "-q", "--force", GRABBER_COMMIT]) != 0:
        return False
    return run(["npm", "ci", "--no-audit", "--no-fund"], cwd=GRABBER_DIR) == 0


def grab() -> list[str]:
    GUIDES.mkdir(parents=True, exist_ok=True)
    failed = []
    for group in GRAB_GROUPS:
        code = run(
            [
                "node", "-r", "@swc-node/register", "scripts/commands/epg/grab.ts",
                "--sites=" + ",".join(group),
                "--output=" + str(GUIDES / "{site}.xml"),
                "--days=2", "--maxConnections=5",
            ],
            cwd=GRABBER_DIR,
        )
        if code != 0:
            failed.append(",".join(group))
    return failed


def build() -> int:
    args = [sys.executable, str(ROOT / "tools" / "build_epg.py"), *COUNTRIES, "--out", str(ROOT)]
    for code, names in SINGLE_FILES.items():
        for name in names:
            args += ["--file", f"{code}={GUIDES / (name + '.xml')}"]
    for code, names in REGIONAL_FILES.items():
        for name in names:
            args += ["--regional-file", f"{code}={GUIDES / (name + '.xml')}"]
    return run(args)


def main() -> int:
    if not ensure_grabber():
        print("grabber setup failed; keeping the current database", file=sys.stderr)
        return 1
    failed_groups = grab()
    if failed_groups:
        print("grab exited with errors for: " + "; ".join(failed_groups), file=sys.stderr)
    # The builder reports each failing country itself and still writes the others, so the
    # database is committed even when one country fails.
    if build() != 0:
        print("one or more countries failed to build; see the log above", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
