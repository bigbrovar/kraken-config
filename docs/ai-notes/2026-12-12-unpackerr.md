# AI note: Unpackerr is back (2026-12-12)

Written by Claude (Claude Code), on request. Says what was added, why, how it
was checked, and what is still to do outside this repo.

## Why

Unpackerr was removed on 2025-11-14 (commit 4d7e84b). Since then nothing has
extracted RAR releases. Sonarr, Radarr and Lidarr find no video file in such a
download, and the import stalls without a clear error.

A check of `/mnt/Dune/Media/downloads` on dune on 2026-12-12 found 10 RAR sets
that had never been imported. Seven were real episodes missing from the
library. Three were malware: a Windows `.exe` and a decoy video packed in a
RAR, made to look like episodes. The seven were extracted by hand and
imported, and the three deleted. This app is so that does not build up again.

## What was added

| File | What |
|---|---|
| `platform/unpackerr/application.yaml` | ArgoCD app, sync wave 52, after the apps it talks to |
| `configs/media-apps/unpackerr/manifests.yaml` | Config PVC, Deployment, Service, Ingress for `unpackerr.homelab.org.ng` |
| `configs/sealed-secrets/unpackerr-secrets-sealed.yaml` | API keys for Sonarr, Radarr, Lidarr and the web UI password |

## Decisions

- **Talks to the apps' APIs, not a watched folder.** Unpackerr asks each app
  for queue items that are finished but not imported, and only extracts
  those. The paths the apps report are `/media/downloads/<release>`, because
  of their remote path mapping from the seedbox
  (`/home/twalker9/downloads/qbittorrent/` to `/media/downloads/`). Unpackerr
  mounts the same `media-root-pvc` at the same `/media`, so those paths work
  as they are. `PATHS_0=/media/downloads` is the fallback.
- **Extracts into a temporary folder, then moves the files back.** This
  matters. When a RAR was extracted by hand straight into its download folder,
  Sonarr imported the video while it was still being written.
- **Runs as uid 911, group 1000.** Sonarr, Radarr and Lidarr really run as
  911: the linuxserver images apply `PUID=1000` by editing `/etc/passwd`,
  which `readOnlyRootFilesystem: true` blocks. ZFS on dune only lets the owner
  of a file hardlink it, so extracted files have to belong to 911 or the apps
  copy them. The seedbox sync job on dune chowns downloads to 911 for the same
  reason. If the apps ever change uid, change `runAsUser` here and that job
  together.
- **`DELETE_ORIG=false`** for every app. These are torrents. The originals
  are only staging copies on dune (seeding happens on the seedbox), but
  deleting a whole download folder is not Unpackerr's job.
- **Image `v1.0.1`, not `v1.1.0`.** v1.1.0 came out on 2026-11-30, under two
  weeks before this was written. Renovate can raise it later.
- **v1 config format.** v1.0.0 changed the Starr sections to map keys
  (`[sonarr.0]`). Environment names follow that: `UN_SONARR_0_URL`,
  `UN_SONARR_0_API_KEY`, `UN_SONARR_0_PATHS_0`. The old manifest used
  `[paths]`, `[folders]` and `[qbit]` sections, which Unpackerr does not have.
- **amd64 nodes only,** like checkrr. Extraction is heavy NFS traffic.
- **Web UI** on port 5656 behind Traefik with the wildcard certificate.
  Login is `admin:<password>`, in the sealed secret. To read it:
  `kubectl get secret unpackerr-secrets -n media -o jsonpath='{.data.ui-password}' | base64 -d`

## How it was checked

- `kubectl apply --dry-run=server` on all six objects against the live
  cluster: all accepted.
- `yamllint` with the repo's config: clean.
- The image tag exists for amd64, arm and arm64 on ghcr.io and Docker Hub.
- The three API keys were read from each app's `config.xml` and sealed
  straight away. They were never printed or written down in plain text.
- Not checked yet: the running app. Check after the merge, below.

## After merging

1. Check the pod is Running and its log shows Sonarr, Radarr and Lidarr
   connected: `kubectl logs -n media deploy/unpackerr | head -40`
2. DNS for `unpackerr.homelab.org.ng`. There is no wildcard record. The name
   goes in `adguard_local_names` in the infra-ansible repo (its own pull
   request), then the two manual steps in its `docs/adguard-home.md`: run
   `playbooks/centauri.yml`, and add the pfSense host override.
3. Open the web UI and log in.

## Known gap

Unpackerr extracts whatever is in the archive, including Windows programs.
The rclone filter on dune blocks loose `.exe` files, but not ones inside a
RAR. Sonarr does not import `.exe` files, but a decoy video packed with one
could be imported as the episode. Worth a Sonarr and Radarr release profile
that rejects the groups seen doing this (MeGusta, EDITH, on public trackers),
or a Prowlarr indexer that filters them.
