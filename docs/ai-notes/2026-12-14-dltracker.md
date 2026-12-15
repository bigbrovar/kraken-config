# AI note: dltracker, a page for the download pipeline (2026-12-14)

Written by Claude (Claude Code), on request.

## Why

A download passes through three systems: qBittorrent on the Ultra.cc
seedbox, dune's rclone cron job (TrueNAS cron job 1) that copies finished
torrents into `/mnt/Dune/Media/downloads`, and Sonarr, Radarr or Lidarr
importing from there. Each shows only its own part, and the rclone job
shows nothing. Following a download meant guessing.

## What it shows

`https://downloads.homelab.org.ng`, refreshed every 15 seconds:

| Section | Source |
|---|---|
| Cards: on seedbox, waiting to copy, copying, waiting for import, blocked or failed, imported, free space | all below |
| Pipeline table: seedbox %, copy %, import state with the app's message | app queues plus the media share |
| Imported, last 48 hours, with the target folder | app history (`downloadFolderImported`) |
| Failed | app history (`downloadFailed`, `importFailed`) |
| In downloads but not imported by any app | folders in `downloads` with files from the last 7 days that no queue item or import (last 7 days) refers to: stopped downloads, manual torrents |
| Sync running, MB/s, time left | growth of the files in downloads between refreshes |

## How it works

- `app.py`: Python standard library only. A background thread refreshes
  every 30 seconds and the page reads the cached result from `/api/status`.
- Copy progress: finished files plus rclone's `*.partial` files in the
  item's `outputPath`. 97% or more counts as copied, because the rclone job
  skips executables.
- An app's "No files found are eligible for import" warning is hidden
  while the copy is still running: it only means the files have not
  arrived. "Import blocked" is likewise shown only once the copy is done.
- A Sonarr item that is blocked only because extras or samples are left
  ("already imported" plus sample messages) counts as imported.
- The ConfigMap comes from a kustomize `configMapGenerator`, so a change to
  `app.py` or `index.html` rolls the pod by itself.

## Decisions

- **No qBittorrent login.** The apps already poll qBittorrent and report
  size, progress and ETA in their queues. Torrents added by hand are not in
  any queue; they appear in the "not imported" list once copied.
- **Own sealed secret** (`dltracker-secrets`, the three API keys) rather
  than reading Unpackerr's, so removing one app does not break the other.
- **Read only.** GET calls only, media share mounted `readOnly`, read-only
  root file system, uid 911.
- **No login on the page.** It is reachable on the LAN only and shows
  release names and sizes, nothing else. Add a Traefik basic-auth middleware
  if that changes.
- **Image `python:3.13.18-alpine3.24`** (2026-11-12, older than two weeks).

## After merging

1. DNS: `downloads` in `adguard_local_names` in infra-ansible (own pull
   request), then `playbooks/centauri.yml` and the pfSense host override.
2. Open `https://downloads.homelab.org.ng`.

## Testing done

Run locally against the real Radarr, Sonarr and Lidarr with a sparse copy
of dune's downloads folder (same names and sizes): 44 items waiting to copy,
9 copying, imports with their target folders, failures merged per download,
and the untracked list showing torrents stopped on 2026-12-13 whose files
had already reached dune. `APP_MEDIA_ROOT` exists only for such a test,
where the share is not at `/media`.

## Changed on 2026-12-14 (later): layout

- Top: the copy batch as a whole (GB left, MB/s, time left, one bar) and
  free space; under it the stages as a flow with counts.
- Sections only when they have items: needs attention, copying (posters,
  GB copied of total), on the seedbox, waiting for import, up next (first
  10, episodes of one series grouped), recently imported as a poster grid
  (one tile per title), failed, and the untracked list folded away.
- Quality and audio tags (Remux-1080p, TrueHD Atmos, DTS-HD MA, 5.1) are
  parsed from the release name in the browser.
- Server: poster URLs from the apps' records (TMDB, TVDB, album covers; the
  browser loads them from those sites), a group key per series or film, and
  a smoothed copy speed.

## Secrets and exposure

- The API keys reach the pod only from `dltracker-secrets`, a SealedSecret.
  The file in the repo is encrypted with the cluster controller's public
  key; only the controller in kube-system can decrypt it. Checked on
  2026-12-14: none of the three keys appears in the repo, its history or
  the page's `/api/status` output.
- The page sends the browser release names, sizes, paths under /media,
  free space and poster URLs. No keys, no download client details beyond
  the client's name.
- `downloads.homelab.org.ng` has no public DNS record and no Cloudflare
  tunnel route (checked: public lookup empty, Cloudflare answers 530), so it
  is reachable from the LAN only. If it is ever published, put an auth
  middleware in front first.

## Changed on 2026-12-14 (third pass): the page redrawn as a route

Written by Claude, on request. Only `index.html` changed; `app.py` and the
manifests are untouched.

- **Layout.** One line runs down the page with the stages as stops, in the
  order a download travels: Seedbox (downloading, then finished and waiting
  for the copy job), On the way to dune (copying), dune (waiting for
  import, or stuck), Library (arrived in the last 48 hours, as posters).
  The same layout serves desktop and phone. On desktop a side column holds
  space on dune, failures and the folders no app imported.
- **Headline.** One sentence says where things stand: how much is left to
  copy, the time left at the measured speed, how many are copying and
  waiting. It counts down between refreshes at that speed.
- **Space on dune** also shows what is left to copy as a hatched piece of
  the bar, and warns if it will not fit.
- **Rows.** Episodes of a series in one stage share a row. Tap a row for
  the release names, indexer and the app's messages. Tap a poster in the
  Library for quality and target folder.
- **Motion, each with a meaning.** The dashes on the copy leg move only
  while the copy job runs, faster at higher speed, and stop when the data
  is stale. Bars ease to new values. A row that changes place or stage
  slides there. A new arrival drops onto the shelf with a green ring.
  `prefers-reduced-motion` turns all of it off.
- **Refresh.** Every 15 seconds the page updates the existing elements
  rather than redrawing, so scroll position, opened rows and loaded
  posters stay as they are. It does not poll in a background tab, and
  says so in red when the data is older than two minutes or the tracker
  cannot be reached.
- **Untrusted strings.** All API text goes in with `textContent`; there is
  no `innerHTML`. Poster URLs must be https (or this server) and are set
  as `img.src`. A Content-Security-Policy meta tag allows only inline
  code, the page's own API and https images. TMDB posters are requested
  at w154 and w342 instead of the original size.
- **Fonts.** System fonts only: a condensed stack (Bahnschrift, DIN
  Alternate, Roboto Condensed, Nimbus Sans Narrow) for headings and
  figures, the system UI font for text.
- **Not shown.** Queue items the server marks `imported` are left out, as
  before; the Library shelf comes from the import history.

Tested in headless Chrome at 1280 and 390 px, light and dark, against
generated data in the shape `app.py` returns (the sample file named in the
task was not reachable from the session): busy, a later refresh with rows
changing stage, idle, no data, and hostile strings in every field plus the
pre-#246 shape without `poster`, `group`, `season` and `have`. No script
ran from the hostile data and there was no sideways scroll on the phone.
Not run: `kubectl kustomize ... | kubectl apply --dry-run=server`, since
only `index.html` changed and the session has no cluster access.

## Changed on 2026-12-14: client errors shown at every stage

When the seedbox disk filled up, qBittorrent put every new torrent in an
error state. Radarr reported "qBittorrent is reporting an error", but the
page showed those downloads as ordinary 0% rows, because only import
problems (blocked, failed) were treated as trouble.

- `app.py`: each queue item gets `error`, the app's `errorMessage` when the
  download client reports a problem (disk full, stalled, client error).
  Normal states such as "downloading metadata" or "queued" are not errors.
- `index.html`: an item with `error` is trouble in every stage: red state
  ("Error on the seedbox, not downloading" on the seedbox), the reason under
  it, a red bar, sorted first in its stage, and a red banner at the top
  ("N downloads report an error") that scrolls to the first one.

Note: qBittorrent does not restart errored torrents by itself once the cause
is gone; they need Force resume in its web UI.

## Changed on 2026-12-15: the failed list only shows open problems

Written by Claude, on request. The side column listed every failure of the
last 48 hours, including downloads marked failed on purpose (a release
swapped for a smaller one, a dead torrent discarded) and failures already
fixed by a later import. There was no way to clear them.

- `app.py`: a failure is left out when it was "Manually marked as failed",
  or when the same film, episode or album (matched by `movieId`,
  `episodeId` or `albumId`) was imported after it.
- `index.html`: a **Clear** button on the Failed section hides the failures
  shown at that moment. The list of cleared ones is kept in the browser's
  `localStorage` only, so the tracker stays read only; another browser or
  phone still shows them. A new failure has a new key and appears again.

Tested: against the live apps (the 7 entries listed then were all manual and
are gone), with made-up history (a resolved film and a manual one dropped; a
real failure, a failure after an older import, and a failed episode next to
an imported one still shown), and in headless Chrome (Clear hides the
section, it stays hidden after a reload, a new failure shows on its own).

## Changed on 2026-12-15: CPU throttling

Written by Claude, on request. The pod raised CPUThrottlingHigh: about 36%
of its CPU periods were throttled, although its average use was around
1 millicore.

- Cause: every refresh (30 s) asked each app for 3000 history records with
  full series, film or album data. From Sonarr that was 17.6 MB of JSON,
  parsed in one burst, while only about 500 records fell in the 7-day
  window the tracker uses.
- `app.py` now calls `/history/since?date=<7 days ago>` (2.7 MB from
  Sonarr, 1.8 MB from Radarr) and sorts the result newest first, with the
  record id as tiebreak, as the paged call returned it. CPU per refresh,
  measured locally: 0.26 s before, 0.08 s after. Output compared with the
  previous version on live data: identical.
- CPU limit raised from 500m to 1000m, like the other media apps, so a
  parsing burst is not throttled.
