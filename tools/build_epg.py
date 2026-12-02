#!/usr/bin/env python3
"""
Builds the compact per-country guide files that the Nuvio apps download.

Inputs, per country, are XMLTV guides. Each one is either:
  - a URL (e.g. a guide published by a grabber server), or
  - a local XMLTV file produced by the iptv-org/epg grabber (see tools/epg/README).

A channel is kept for a country only when its XMLTV id carries that country's code
(e.g. "...us@SD", "...sa@..."). That lets one regional guide feed several countries.

Output (default ./epg-db):
  <code>.json.gz   gzipped JSON, see below
  index.json       the countries with sizes, counts and checksums

Compact file layout:
  {
    "country": "us",
    "generated": 1785000000,                 # unix seconds
    "windowStart": ..., "windowEnd": ...,
    "channels": [{"id": "...", "name": "...", "icon": "..."}],
    "programmes": [[channelIndex, startMin, stopMin, "title"], ...]
  }
Times are minutes since the unix epoch. Descriptions are dropped to keep the file small.

Usage:
  python build_epg.py us                                  # from the built-in URL list
  python build_epg.py --file in=guides/dishtv.in.xml --file in=guides/jiotv.com.xml in
  python build_epg.py --out epg-db us sa eg ae ma
"""

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict

PLAYLIST_URL = "https://iptv-org.github.io/iptv/countries/{code}.m3u"
USER_AGENT = "nuvio-epg-builder/1.0"
WINDOW_HOURS_AHEAD = 48
KEEP_PAST_HOURS = 2

# Guide URLs that are verified to be for their own country. The iptv-org playlist headers
# for uk, ca, de and fr point at the US guide, so they are not used.
URL_SOURCES = {
    "us": ["https://epg.kanya.io/us/guide.xml.gz"],
}

COUNTRY_NAMES = {
    "us": "United States", "uk": "United Kingdom", "ca": "Canada", "de": "Germany",
    "fr": "France", "tr": "Turkey", "br": "Brazil", "in": "India", "sa": "Saudi Arabia",
    "eg": "Egypt", "ae": "United Arab Emirates", "ma": "Morocco",
}

XMLTV_TIME = re.compile(r"^(\d{14})\s*([+-]\d{4})?$")


def fetch(url: str, timeout: int = 300) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def read_xml(data: bytes) -> bytes:
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def xmltv_to_unix(value: str) -> int:
    """'20261202230000 +0000' -> unix seconds."""
    match = XMLTV_TIME.match(value.strip())
    if not match:
        raise ValueError(f"bad XMLTV time: {value!r}")
    stamp = dt.datetime.strptime(match.group(1), "%Y%m%d%H%M%S")
    offset = match.group(2) or "+0000"
    sign = 1 if offset[0] == "+" else -1
    hours, minutes = int(offset[1:3]), int(offset[3:5])
    stamp = stamp.replace(tzinfo=dt.timezone(sign * dt.timedelta(hours=hours, minutes=minutes)))
    return int(stamp.timestamp())


class Collector:
    """Gathers channels and programmes from several XMLTV guides into one list."""

    def __init__(self, window_start: int, window_end: int):
        self.window_start = window_start
        self.window_end = window_end
        self.channels: dict[str, dict] = {}
        self.programmes: list[tuple[str, int, int, str]] = []
        self.seen: set[tuple[str, int, str]] = set()
        # Channels from a single-country guide: all of them belong to that country.
        self.single_ids: set[str] = set()

    def add(self, xml_bytes: bytes, single: bool) -> None:
        for _, elem in ET.iterparse(io.BytesIO(xml_bytes), events=("end",)):
            if elem.tag == "channel":
                chan_id = elem.get("id", "")
                if chan_id and single:
                    self.single_ids.add(chan_id)
                if chan_id and chan_id not in self.channels:
                    name_el = elem.find("display-name")
                    icon_el = elem.find("icon")
                    self.channels[chan_id] = {
                        "id": chan_id,
                        "name": (name_el.text or "").strip() if name_el is not None else chan_id,
                        "icon": icon_el.get("src", "") if icon_el is not None else "",
                    }
                elem.clear()
            elif elem.tag == "programme":
                chan_id = elem.get("channel", "")
                try:
                    start = xmltv_to_unix(elem.get("start", ""))
                    stop = xmltv_to_unix(elem.get("stop", ""))
                except ValueError:
                    elem.clear()
                    continue
                if stop > self.window_start and start < self.window_end:
                    title_el = elem.find("title")
                    title = (title_el.text or "").strip() if title_el is not None else ""
                    key = (chan_id, start, title)
                    if title and key not in self.seen:
                        self.seen.add(key)
                        self.programmes.append((chan_id, start // 60, stop // 60, title))
                elem.clear()


def build_country(code: str, sources: list[tuple[str, bytes, bool]], out_dir: str, now: int) -> dict:
    window_start = now - KEEP_PAST_HOURS * 3600
    window_end = now + WINDOW_HOURS_AHEAD * 3600
    collector = Collector(window_start, window_end)
    for label, data, single in sources:
        print(f"[{code}] reading {label} ({'single-country' if single else 'regional'})", flush=True)
        collector.add(read_xml(data), single)

    # Guard against a guide that is really another country's: a single-country guide must name
    # most of its channels with this country's code (the iptv-org playlists once pointed a UK
    # request at the US guide).
    tag = f".{code}"
    total = len(collector.channels)
    tagged = {cid for cid in collector.channels if tag in cid.lower()}
    single_total = len(collector.single_ids)
    single_tagged = len(tagged & collector.single_ids)
    if single_total and single_tagged / single_total < 0.2:
        raise RuntimeError(
            f"{code}: single-country guide does not look like {code} "
            f"({single_tagged} of {single_total} channel ids carry '{tag}'); not written"
        )
    # Keep this country's channels: all of a single-country guide, and only the tagged ones
    # from a regional guide.
    country_ids = tagged | collector.single_ids
    if not country_ids:
        raise RuntimeError(f"{code}: no channels for this country ({total} channels read)")

    programmes_by_channel: dict[str, list] = defaultdict(list)
    for chan_id, start_min, stop_min, title in collector.programmes:
        if chan_id in country_ids:
            programmes_by_channel[chan_id].append([start_min, stop_min, title])

    # Ship only channels that have programmes in the window, numbered in a stable order.
    kept_ids = sorted(programmes_by_channel)
    index_of = {cid: i for i, cid in enumerate(kept_ids)}
    kept_channels = [collector.channels[cid] for cid in kept_ids]
    kept_programmes = [
        [index_of[cid], start, stop, title]
        for cid in kept_ids
        for start, stop, title in sorted(programmes_by_channel[cid])
    ]

    if not kept_programmes:
        raise RuntimeError(f"{code}: no programmes in the window; nothing written")

    payload = {
        "country": code,
        "generated": now,
        "windowStart": window_start,
        "windowEnd": window_end,
        "channels": kept_channels,
        "programmes": kept_programmes,
    }
    data = gzip.compress(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), 9)
    path = os.path.join(out_dir, f"{code}.json.gz")
    with open(path, "wb") as handle:
        handle.write(data)

    summary = {
        "code": code,
        "name": COUNTRY_NAMES.get(code, code.upper()),
        "file": f"{code}.json.gz",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "channels": len(kept_channels),
        "programmes": len(kept_programmes),
        "windowStart": window_start,
        "windowEnd": window_end,
    }
    print(
        f"[{code}] {summary['channels']} channels, {summary['programmes']} programmes, "
        f"{summary['bytes'] / 1e6:.2f} MB compressed",
        flush=True,
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("countries", nargs="+", help="country codes, e.g. us in sa")
    parser.add_argument(
        "--file", action="append", default=[], metavar="CODE=PATH",
        help="a local XMLTV file from a single-country source (repeatable)",
    )
    parser.add_argument(
        "--regional-file", action="append", default=[], metavar="CODE=PATH",
        help="a local XMLTV file from a multi-country source; only the channels tagged with CODE are kept",
    )
    parser.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "..", "epg-db"))
    args = parser.parse_args()

    local: dict[str, list[tuple[str, bool]]] = defaultdict(list)
    for flag, single in ((args.file, True), (args.regional_file, False)):
        for item in flag:
            code, _, path = item.partition("=")
            if not path:
                parser.error(f"expected CODE=PATH, got {item!r}")
            local[code.lower()].append((path, single))

    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    now = int(time.time())

    index_path = os.path.join(out_dir, "index.json")
    existing = {}
    if os.path.exists(index_path):
        with open(index_path, encoding="utf-8") as handle:
            existing = {c["code"]: c for c in json.load(handle).get("countries", [])}

    failures = []
    for code in args.countries:
        code = code.lower()
        try:
            sources: list[tuple[str, bytes, bool]] = []
            for path, single in local.get(code, []):
                with open(path, "rb") as handle:
                    sources.append((path, handle.read(), single))
            for url in URL_SOURCES.get(code, []):
                sources.append((url, fetch(url), True))
            if not sources:
                raise RuntimeError(f"{code}: no source given (use --file {code}=PATH or --regional-file {code}=PATH)")
            existing[code] = build_country(code, sources, out_dir, now)
        except Exception as error:  # keep going: one bad country must not stop the rest
            failures.append(code)
            print(f"[{code}] FAILED: {error}", file=sys.stderr, flush=True)

    index = {
        "generated": now,
        "countries": sorted(existing.values(), key=lambda c: c["code"]),
    }
    with open(index_path, "w", encoding="utf-8") as handle:
        json.dump(index, handle, indent=2)
    print(f"index written: {index_path}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
