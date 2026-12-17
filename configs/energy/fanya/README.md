# Fanya on Kraken

Fanya is the personal weather station dashboard. Its code and image are in
`bigbrovar/fanya`. This folder is how it runs on the cluster. The ArgoCD
application that points here is `platform/fanya/application.yaml`.

This note was written on 5 December 2026, the day Fanya first went live. It
says what was added to this repo, what each piece is for, and what is still
open. `AGENTS.md` in the fanya repo has the fuller story.

## What is here

`manifests.yaml` holds five things, all in the `energy` namespace:

| Piece | What it is for |
| --- | --- |
| Deployment `fanya` | Runs one copy of the app from `ghcr.io/bigbrovar/fanya:latest`. |
| Service `fanya` | Gives the app a stable address inside the cluster, on port 80. |
| Ingress `fanya` | Serves `fanya.homelab.org.ng` on the home network through Traefik, with the wildcard certificate. |
| Job `fanya-load-daily` | Loads the daily weather log that ships in the image into InfluxDB, after every sync. |
| CronJob `fanya-rollup-daily` | Every night at 00:30 Lagos time, adds the days since the last one in the daily log, built from the station's raw readings. Added 17 December 2026: before it, History stopped at 2026-12-03, where the import ends. |

## Why the `energy` namespace

Weather is not energy, but everything Fanya talks to lives there, and a
Secret cannot be used from another namespace. Being in `energy` let Fanya
go live without sealing a single new secret. It borrows these:

| Secret | Key | Used for |
| --- | --- | --- |
| `telegraf-secrets` | `mqtt-username`, `mqtt-password` | Logging in to Mosquitto to read the weather topics. The Deye app borrows the same login. |
| `rana-secrets` | `influx-token` | Reading InfluxDB. This is Rana's read-only token. |
| `rana-secrets` | `turnstile-secret` | The human check in front of History. Fanya uses Rana's Turnstile widget. |
| `influxdb-auth` | `admin-token` | The load Job and the rollup CronJob, to write the daily log. The rollup setup Job uses it the same way. |

Each of these should become Fanya's own when convenient. The admin token
is the one most worth replacing, with a token that can write only to
the `solar_5m` bucket.

## Where the app gets its readings

Set by the environment variables on the Deployment:

1. **MQTT** (`MQTT_HOST`): the `helio/weather/...` topics on the cluster broker,
   which Home Assistant publishes from the Ecowitt gateway. The normal source.
2. **The gateway** (`GW_HOST`): asked directly when MQTT has been quiet for two
   minutes, so a broker or Home Assistant outage does not blank the page. If
   the gateway's address changes, `GW_HOST` is the one line to edit. The gateway
   is on the same network as the k3s nodes, so no firewall rule is needed. If
   it moves to another network, pfSense must let the nodes reach it on TCP 80.
3. **InfluxDB** (`INFLUX_URL`, `INFLUX_TOKEN`): the 24 hour charts, and the last
   value of any reading MQTT has not sent since the app started.

`DAILY_SOURCE=influx` makes the History page read the daily log from InfluxDB.
If InfluxDB has nothing for a range, the app answers from the file inside
its image, so that page cannot go blank.

## The human check on History

Visitors who reach Fanya through Cloudflare pass a Turnstile check before
the History data is served, and are limited to 30 History reads a minute.
Rana does the same for its zoom and stats. The Now page is open to everyone.

- `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET` are Rana's. The widget in
  Cloudflare (Turnstile, then the widget's settings, Hostname Management)
  must list Fanya's public hostname, or the check will not render there.
- `TRUSTED_HOSTS` names the home address. A request for it that did not
  come through Cloudflare skips the check and the limits.
- If the secret is missing, History is locked for outside visitors, not
  opened. The home address is unaffected.
- To switch the check off, set `TURNSTILE_SITE_KEY` to an empty value.

## The load Job

`fanya-load-daily` is an ArgoCD PostSync hook, like `influxdb-rollup-setup`.
It writes 1,425 days (7 June 2022 to 3 December 2026) to measurement
`weather_daily` in the `solar_5m` bucket, which is kept forever.

- It is safe to re-run. A day already there is replaced by the same values.
  It never deletes anything.
- It needs the loader, which is in the fanya image from pull request 2 of
  that repo onward.
- A completed Job with a log line saying 1,425 days were loaded means the
  history is in InfluxDB.

## Addresses

- **Home**: `fanya.homelab.org.ng`. The name is in the AdGuard Home list in
  `bigbrovar/infra-ansible`.
- **Public**: `fanya.openculture.org.ng`. This is **not in code**. It is a
  published application route on the existing Cloudflare Tunnel named `rana`,
  added by hand in the Cloudflare dashboard, pointing at
  `http://fanya.energy.svc.cluster.local:80`. The tunnel's connector is the
  `rana-cloudflared` Deployment. If that Deployment or tunnel is ever removed,
  Fanya's public address goes with it.

## The image

The fanya repo is private, so its image package started private. It was set
to public by hand, as Rana's was. The image holds the app code and the daily
weather log, and no secrets. With `latest` and `imagePullPolicy: Always`, a
restart of the pod picks up the newest build.

## How it was added

| Pull request | What it did |
| --- | --- |
| 227 | Added the app, first in a `weather` namespace, then moved to `energy`, reading live data from InfluxDB. |
| 228 | Changed the live source to MQTT, with the gateway as stand-in. |
| 229 | Added the load Job and switched the History page to InfluxDB. |
| 231 | Turned on the human check in front of History. |

## Open items

1. Confirm the load Job completed on the cluster. It was tested against a
   stand-in for InfluxDB, not the real one.
2. A daily summary task in InfluxDB, so the History page grows past
   3 December 2026. It belongs beside the rollup task in `configs/energy/influxdb/`.
3. Fanya's own broker login and InfluxDB tokens, in a sealed `fanya-secrets`.
4. The public route in code, when Cloudflare moves to code.
5. Fanya's own Turnstile widget, so it does not share Rana's.
