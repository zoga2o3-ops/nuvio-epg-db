# Nuvio guide database

Country TV guides for Nuvio desktop Live TV. A channel with no guide of its own in its playlist is
filled in from the guide of its own country, when the user has downloaded that country.

## Files

- `index.json`: the list of countries, with each file's size, sha256, channel and programme counts, and window.
- `<code>.json.gz`: one country. Gzipped JSON:

```json
{
  "country": "us",
  "generated": 1796232280,
  "windowStart": 1796223740,
  "windowEnd": 1796403740,
  "channels": [{ "id": "...", "name": "...", "icon": "..." }],
  "programmes": [[channelIndex, startMinutes, stopMinutes, "title"]]
}
```

`windowEnd` is unix seconds. Times in `programmes` are minutes since the epoch. A file whose window has
ended is not used by the app, so the database must be rebuilt about every day.

## Updating

`.github/workflows/update.yml` runs `update.py` every day at about 03:17 UTC, and can be started by hand
from the Actions tab. `update.py` clones the iptv-org/epg grabber at a pinned commit, grabs two days of
XMLTV for each site, then builds the country files with `tools/build_epg.py`. The workflow commits only
when something changed. A country that fails keeps its last good file, and the app skips files whose
window has ended.

To add a country or site, edit the lists at the top of `update.py`.

The builder refuses a single-country guide when fewer than 20% of its channel ids carry that country's
code. Brazil currently fails this check and is not in the database.

## Known gaps

- Morocco (ma) and Canada (ca) have no usable source yet, so their sites are not grabbed.
- Brazil is blocked by the guard above.

## Licensing

The guide data comes from XMLTV sources and iptv-org. Their licences have not been checked yet. Do not
publish this database publicly until they have been.
