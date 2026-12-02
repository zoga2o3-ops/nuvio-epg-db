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

## Rebuilding

From the main repository root:

```bash
python tools/epg/build_epg.py us in sa ae eg uk de fr tr --out epg-db
```

The builder refuses a country when fewer than 20% of its channel ids carry that country's code.
Brazil currently fails this check and is not in the database.

## Known gaps

- Morocco (ma) and Canada (ca) have no usable source yet.
- Brazil is blocked by the guard above.

## Licensing

The guide data comes from XMLTV sources and iptv-org. Their licences have not been checked yet. Do not
publish this database publicly until they have been.
