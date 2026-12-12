# AI note: Telegram alerts for Radarr, Sonarr and Lidarr health (2026-12-12)

Written by Claude (Claude Code), on request. Says what was added, why, and
how it was checked.

## Why

From 2026-12-07 08:31 to 2026-12-12 Radarr could not reach qBittorrent on
the seedbox ("Unable to communicate with qBittorrent UC", "Http request timed
out"). The seedbox was reachable and Sonarr, with the same settings, worked.
Deleting the Radarr pod fixed it. Radarr's own health page showed the error
the whole time, but nothing reported it, and no movie downloaded for five
days. At the same time IPTorrents had been failing in Prowlarr for days,
which left Radarr with only YTS.

## What was added

| File | What |
|---|---|
| `platform/exportarr/application.yaml` | ArgoCD app, sync wave 54 |
| `configs/media-apps/exportarr/manifests.yaml` | Exportarr Deployment (one container per app), Service, ServiceMonitor, PrometheusRule |
| `configs/sealed-secrets/exportarr-secrets-sealed.yaml` | API keys for Radarr, Sonarr, Lidarr |

Exportarr v2.3.0 reads each app's API and exposes, among others:

- `<app>_system_health_issues{source, type, message}`: 1 for each entry on the
  app's System > Status page.
- `<app>_system_status`: 1 when the app answers.

Prometheus (kube-prometheus-stack) picks up the ServiceMonitor and the rules
from any namespace. Alertmanager already sends everything to Telegram.

## Alerts

| Alert | Fires when | For | Severity |
|---|---|---|---|
| `ArrHealthError` | any health entry of type error, e.g. download client unreachable, no indexers available | 30m | critical |
| `ArrIndexerFailing` | the apps' own "indexer failing for more than 6 hours" check | 1h | warning |
| `ArrUnreachable` | an app does not answer the exporter, or the exporter is down | 15m | critical |

Warnings such as "new update available" do not alert.

The Telegram message reads, for example:
`FIRING: ArrHealthError (critical) • radarr: DownloadClientCheck Unable to communicate with qBittorrent UC`

## How it was checked

- `promtool check rules`: 3 rules, valid.
- `promtool test rules` with made-up series: a Radarr download client error
  fires `ArrHealthError` at 35 minutes and not at 20; a Sonarr IPTorrents
  failure fires `ArrIndexerFailing`; Lidarr answering 0 fires
  `ArrUnreachable`; an update notice fires nothing.
- `kubectl apply --dry-run=server` on all six objects: accepted.
- `yamllint`: clean.
- The metric names come from Exportarr's source at v2.3.0
  (`internal/arr/collector/health.go`, `status.go`). A local test run of the
  exporter was not done.

## After merging

1. `kubectl get pods -n media -l app=exportarr`: Running, 3/3.
2. In Prometheus, `radarr_system_health_issues` should have series. Right now
   Sonarr has an IPTorrents/EZTV indexer failure, so `ArrIndexerFailing`
   should fire within about an hour of the first scrape. That doubles as the
   test that Telegram delivery works.
3. If the same Radarr timeout comes back, the fix that worked was
   `kubectl delete pod -n media -l app=radarr`.
