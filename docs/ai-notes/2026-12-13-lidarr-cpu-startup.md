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

## Follow-up the same evening: the first change was not enough

After #241 the new pod still restarted four times in ten minutes. Two
things the first diagnosis missed:

- lidarr answers `/ping` within a minute of starting, before the library
  scan begins. The startup probe therefore passed at once and stopped
  watching, and the liveness probe (10 s timeout, 6 misses, about a minute)
  killed it during the scan as before.
- The replacement pod was scheduled on krakenarm01, a Raspberry Pi 4. No
  media app has any node placement, so lidarr can land on a Pi after any
  restart, where the scan is much slower.

Second change (`fix/lidarr-liveness-scan`):

- Liveness: every 30 s, 15 s timeout, 20 misses, so 10 minutes of silence
  before a restart. Readiness is unchanged and still takes lidarr out of
  the Service while it is busy.
- A preferred (not required) node affinity for `kubernetes.io/arch: amd64`.

## Second follow-up: the scan takes longer than 10 minutes

With #242 the pod ran on krakenlh01 (x86) and was not killed early, but
the web interface did not load. Inside the pod `/ping` did not answer in
20 s, and lidarr used 100% of one core (the limit is two): a single busy
thread, not throttling.

lidarr's own log shows why: each start runs a full scan of `/media/Music`
(22,704 audio files found; the last complete one on 2026-12-12 read
26,161 files at about 20 a second, 20 to 30 minutes), and it does not
answer HTTP while it does. Ten minutes of liveness tolerance still
restarted it before the scan ended, and every restart begins the scan
again.

Third change (`fix/lidarr-liveness-hour`): liveness every 60 s, 30 s
timeout, 60 misses, so an hour of silence before a restart. One scan can
then finish, after which the interface works until the next scan.

Not changed, and worth the owner's look: many unorganised folders landed
in `/media/Music` in the three days before (full discographies, chart
dumps). Fewer stray files there means shorter scans.
