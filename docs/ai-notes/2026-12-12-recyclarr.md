# AI note: Recyclarr manages the Radarr and Sonarr profiles (2026-12-12)

Written by Claude (Claude Code), on request. Says what was added, why, how it
was checked, and how to change it later.

## Why

The owner wants 1080p with at least 5.1 audio, preferring Dolby Atmos or
DTS:X, and 4K when they choose it. A check of Radarr and Sonarr found:

- No custom formats at all, so audio played no part. A 1080p release with
  stereo AAC counted the same as one with TrueHD Atmos.
- Upgrades were off in every profile, so a file never improved.
- Seerr had "4K" servers pointing at the same Radarr and Sonarr as the
  normal ones, which Seerr does not support. That is fixed in Seerr itself,
  not in this repo (see the end).

## What was added

| File | What |
|---|---|
| `platform/recyclarr/application.yaml` | ArgoCD app, sync wave 53 |
| `configs/media-apps/recyclarr/manifests.yaml` | ConfigMap with `recyclarr.yml`, and a CronJob that runs `recyclarr sync` daily at 04:30 Lagos time |
| `configs/sealed-secrets/recyclarr-secrets-sealed.yaml` | Radarr and Sonarr API keys |

## What it sets

Only two profiles per app are managed: **HD-1080p** and **Ultra-HD**. Those
are the ones Seerr already uses (ids 4 and 5). Every other profile is left
alone. In Sonarr, the 94 series on "Any" are not touched.

Audio scores, the same in both profiles and both apps:

| Format | Score |
|---|---|
| TrueHD Atmos, DTS:X | 500 |
| Atmos (undefined), DD+ Atmos | 400 |
| TrueHD, DTS-HD MA | 300 |
| FLAC, PCM | 250 |
| DTS-HD HRA | 200 |
| DD+, DTS-ES | 150 |
| DTS | 120 |
| DD | 100 |
| AAC, Opus, MP3 | 0 |
| 7.1 / 6.1 / 5.1 channels | +50 / +40 / +30 |
| 2.0 Stereo, 1.0 Mono | -10000 |
| BR-DISK, LQ, LQ (Release Title), 3D (Radarr), Upscaled | -10000 |

- **Minimum format score 30.** A release needs 5.1 or better, or a surround
  codec (DD, DTS and up), to be grabbed. A release with no audio
  information, or only "AAC" with no channel count, scores 0 and is skipped.
- **Upgrades on.** HD-1080p upgrades until Bluray-1080p and score 500
  (Atmos or DTS:X reached). Ultra-HD until Bluray-2160p and score 700.
- **Ultra-HD only:** HDR +200, and SDR or Dolby Vision without an HDR
  fallback rejected.
- **Qualities.** HD-1080p allows Remux-1080p, Bluray-1080p and WEB 1080p.
  HDTV-1080p was dropped. Radarr keeps Remux allowed and on top, as before,
  so files that are already Remux are not "upgraded" down to an encode.
  Ultra-HD allows Remux-2160p, Bluray-2160p and WEB 2160p.

Formats come from the TRaSH Guides by their `trash_id`.

## Trade-off to know

Some older or obscure titles only exist as stereo releases. With the
minimum score of 30 they will never be grabbed on these two profiles. For
such a title, pick another profile in Seerr or Radarr ("Any" or "HD -
720p/1080p" are untouched and still take anything).

## How it was checked

- `recyclarr sync --preview` (no changes) against the live Radarr and Sonarr,
  with the same config: all formats would be created and both profiles
  changed as intended.
- The same preview with the CronJob's conditions: read-only root file system,
  uid 1000, an empty `/config` with the config mounted as one file.
- `kubectl apply --dry-run=server` on all four objects: accepted.
- `yamllint .` with the repo config: clean (warnings only in other files).
- Image `ghcr.io/recyclarr/recyclarr:8.8.1` (2026-10-28). 9.0.0 is a new
  major from 2026-11-27, and 9.1.0 came out the day this was written.

## Changing it later

Edit `recyclarr.yml` inside the ConfigMap, not the Radarr or Sonarr web UI.
The next run puts back whatever this file says for the two managed profiles.
To apply a change at once after ArgoCD has synced:

```bash
kubectl create job -n media --from=cronjob/recyclarr recyclarr-manual-$(date +%s)
```

## Seerr (not in this repo)

Seerr's settings live in its own volume. The two "4K" servers ("Radarr 4k",
"Sonarr 4K"), which pointed at the same Radarr and Sonarr as the normal
servers, were removed through Seerr's API. For 4K, request with the
Ultra-HD profile using Seerr's advanced request options.

## Changed on 2026-12-13: lenient audio for TV and classic films

On the owner's request, stereo is now allowed as a fallback where it makes
sense, while multichannel stays strongly preferred:

| Profile | Audio rule |
|---|---|
| Radarr HD-1080p, Ultra-HD (modern films) | Unchanged: strict, 5.1 minimum, stereo -10000 |
| Radarr **HD-1080p Classic** (new, created by Recyclarr) | Lenient |
| Sonarr HD-1080p, Ultra-HD (all TV) | Lenient |

Lenient means: 5.1 +200, 6.1 +225, 7.1 +250, stereo and mono 0, minimum
format score 0, codec scores as before. A DD+ stereo release (150) loses to
AAC 5.1 (200), so multichannel wins whenever it exists, and upgrades replace
a stereo file once a multichannel release appears. Upgrade targets: Sonarr
HD-1080p 600 (DD+ Atmos 5.1), Ultra-HD 800, Radarr Classic 500.

Radarr cannot choose a profile by release year. Films released before 1990
were moved to HD-1080p Classic once, by hand, after this change. New
requests for old films need the profile picked in Seerr's request options.

Checked with `recyclarr sync --preview` against the live apps: Radarr
HD-1080p and Ultra-HD unchanged, Classic created, Sonarr profiles changed as
described.

## Changed on 2026-12-14: smaller normal films, Blockbuster profile

Why: almost every film came in as a 20 to 45 GB Remux, classics included.
Three causes: Remux-1080p was allowed and on top in HD-1080p, lossless audio
(TrueHD, DTS-HD MA, which nearly only ship with Remuxes) scored far above
DD+, and Bluray-1080p had no size limit. The owner wants about 5 GB for a
normal 1080p film and big files only for blockbusters picked by hand.

| Radarr profile | Qualities | Audio |
|---|---|---|
| HD-1080p (default) | Bluray-1080p, WEB 1080p (no Remux) | compact: DD+ Atmos 400, DD+ 300, TrueHD Atmos / DTS:X 300, lossless 150-200, DTS 200, DD 150; 5.1 required |
| HD-1080p Classic | same | compact, stereo allowed |
| Blockbuster (new) | Remux-1080p, Bluray-1080p, WEB 1080p | full table as before (lossless on top); 5.1 required |
| Ultra-HD | unchanged | unchanged |

Size cap, set in Radarr directly (Settings > Quality; Recyclarr does not
manage quality definitions here): Bluray-1080p, WEBDL-1080p and WEBRip-1080p
max 40 MB per minute (about 4.8 GB for two hours), preferred 28. Remux and
2160p qualities have no cap, so Blockbuster and Ultra-HD can still take
large files.

Before this went live, the 54 films with a Remux or a file over 20 GB were
moved to Blockbuster, so Radarr does not start replacing them. Moving a film
back to HD-1080p or Classic lets Radarr replace it with a capped encode.
Seerr's Radarr server uses HD-1080p by default; other profiles can be picked
when requesting.
