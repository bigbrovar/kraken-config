# AI note: lidarr crash loop, CPU limit and startup probe (2026-12-13)

## What happened

heimdall's check of https://lidarr.homelab.org.ng/ started failing with 503
around 20:00 on 2026-12-13. The pod `media/lidarr-dffcbf8d-774tw` (22 days
old) was in CrashLoopBackOff, 8 restarts in about 45 minutes, exit code 137.

Each start went the same way (from `kubectl logs --previous`): migrations
fine, web server listening on 8686, RSS sync of 140 releases, then
`DiskScanService: Scanning /media/Music`. About 2.5 minutes after start the
kubelet killed it: `Liveness probe failed: Get .../ping: context deadline
exceeded`.

## Why

From the cluster's Prometheus:

- Memory: 130 to 360 MiB working set, well under the 1 GiB limit. Not memory.
- CPU: up to 0.98 cores, at the 1-core limit, and throttled in 40% of CFS
  periods over 30 minutes.
- Node krakenlh01: load 0.27, 5 GiB available. Room to spare.

So the scan at start pinned the CPU limit, `/ping` took longer than the
5-second probe timeout, six misses later the pod was killed, and the next
start began the same scan again.

## Change

In `configs/media-apps/lidarr/manifests.yaml`:

- CPU limit 1000m to 2000m (request unchanged at 200m).
- New startupProbe: `/ping`, every 10 s, 10 s timeout, 60 tries, so the
  first scan gets up to 10 minutes before liveness applies.
- Liveness and readiness: timeout 5 s to 10 s; their initial delays are
  dropped, since the startup probe now covers start-up.

## How to check after the merge

ArgoCD syncs it and the pod is replaced (strategy Recreate). Then:

```
kubectl -n media get pods -l app=lidarr
```

should show 1/1 Running with restarts staying at 0, and heimdall's
`lidarr` check (status.homelab.org.ng, Cluster apps) turns green.

## Not checked

Why the scan got heavier now than in the previous 22 days. dune was writing
about 77 MB/s at the time, which may slow the NFS-backed `/media`.
