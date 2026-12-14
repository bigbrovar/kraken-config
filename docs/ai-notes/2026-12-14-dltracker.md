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
