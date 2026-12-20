# AI note: Navidrome for Subsonic apps (2026-12-20)

Written by Claude (Claude Code), on request.

## Why

Lyrion Music Server (LMS) has no Subsonic API, so phone and desktop music
apps (Symfonium, Substreamer, Feishin, Amperfy) cannot use it. Navidrome
serves the Subsonic / OpenSubsonic API from the same music folders. LMS stays
the player for the Squeezebox and Volumio rooms.

## What was added

| File | What |
|---|---|
| `platform/navidrome/application.yaml` | ArgoCD app, sync wave 50 like the other media apps |
| `configs/media-apps/navidrome/manifests.yaml` | Data PVC (Longhorn 5Gi), Deployment, Service, Ingress for `navidrome.homelab.org.ng` |

## Decisions

- **Image `navidrome/navidrome:0.65.0`** (2026-11-29), the current release,
  which fixes ten security advisories. `navidrome/navidrome` is the official
  Docker Hub home from 0.65 on.
- **Home network only.** Plain Traefik ingress on the wildcard certificate,
  no Cloudflare tunnel route (the owner's choice).
- **Music read-only.** `Music` is mounted at `/music` (the first library) and
  `Music-2` at `/music-2`, both read-only from `media-root-pvc`. Every file
  and folder there is world-readable (checked 2026-12-20), so the pod runs as
  uid 1000 with a read-only root file system.
- **Hourly scan** (`ND_SCANNER_SCHEDULE=@every 1h`): NFS sends no change
  events, so the file watcher cannot see new Lidarr imports or beets tag
  changes.
- **Agents `deezer,listenbrainz`**, the 0.65 default; insights collector off.
- **Prefers the x86 nodes**, as Lidarr does, because the first scan of ~21k
  tracks is much slower on a Pi 4.

## Outside this repo

- **DNS:** `navidrome: 172.42.1.10` in infra-ansible `adguard_local_names`
  (infra-ansible PR #102). Applied to adguard-1 on merge, and to centauri
  with only the `adguard` role (the full `playbooks/centauri.yml` also had
  unrelated Frigate, Alloy and Hermes changes waiting, left for the owner).
- **Monitoring:** blackbox check on `https://navidrome.homelab.org.ng/ping`
  in infra-ansible `inventory/group_vars/monitoring/targets.yml` (PR #103).
  The status page reads that list, so Navidrome appears there too.
- **pfSense:** not added. Networks still on pfSense DNS (IOT, TRUSTED,
  MGMT) cannot resolve the name until it is added as an alias on the
  `argocd` host override and logged in infra-network
  `docs/network-state.md`. `ombi` and `downloads` are missing there too.

## Tested (2026-12-20)

- Pod ready on the first rollout; the first scan imported folders with no
  errors in the log.
- Through Traefik: `/app/` and `/ping` answer 200.
- Both AdGuard servers (172.42.0.52, 172.42.0.13) answer 172.42.1.10.

## Not verified

- The web UI first-run steps below (they need the owner's account).
- A Subsonic client login.

## After the first sync

1. Open `https://navidrome.homelab.org.ng` and create the admin account
   (the first user becomes admin).
2. Settings > Libraries: add `/music-2` as a second library.
3. Optional: link a ListenBrainz token in your user settings for scrobbling.
