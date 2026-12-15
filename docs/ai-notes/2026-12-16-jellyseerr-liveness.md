# jellyseerr: the liveness check no longer depends on the internet

Date: 2026-12-16. Change: `configs/media-apps/jellyseerr/manifests.yaml`,
the liveness probe is a TCP check of the app's port in place of an HTTP
GET of `/api/v1/status`. The readiness probe is unchanged.

## Why

jellyseerr had restarted 16 times in 27 days, the last time on 2026-12-15
at 14:24:46 UTC. Each time the container ended with exit code 1 and
`npm error signal SIGTERM`: it was killed from outside, it did not crash.

What the last restart showed:

- From 14:23:53 UTC the pod logged `Failed to retrieve GitHub releases ...
  getaddrinfo EAI_AGAIN api.github.com`, in two streams ten seconds apart
  each. Two streams at the probe period are the liveness and the
  readiness probe: both called `/api/v1/status`, and that page asks
  GitHub for the newest release on every call.
- The liveness probe allowed 6 failures, 10 seconds apart, 5 seconds
  each. 53 seconds after the first warning the kubelet sent SIGTERM.
- The app itself was fine: it finished a Jellyfin scan at 14:20 and its
  download sync ran every minute up to 14:24:00.
- The trigger was a short internet drop. heimdall's check of 1.1.1.1:443
  failed at 14:24 and 14:25 UTC and of 8.8.8.8:443 at 14:25, and CoreDNS
  logged upstream timeouts to pfSense in the same minute.

So a healthy pod was restarted whenever the internet was away for about a
minute. The internet has been dropping like that several times a day
since 2026-12-14 (a Starlink-side fault, looked into separately).

## What the change does

Liveness now only asks whether the app accepts a connection on its port.
A hung or dead process still fails that and is restarted. Readiness stays
on `/api/v1/status`: during an internet drop the pod may be marked not
ready for a moment, and comes back by itself, without a restart.

## Found by

Hermes, in a trial of open-weight models on 2026-12-15: two models
(GLM 5.3 and Qwen4 35B) each reached this cause on their own, and GLM 5.3
proposed this change. Checked by hand against the pod's previous log, its
probe settings and heimdall's internet checks before this was written.

## Checked and not checked

Checked: the manifest still parses (`kubectl apply --dry-run=client`).
Not checked: the pod through a real internet drop after the change. The
restart count of the jellyseerr pod is the measure: it should stop
rising.
