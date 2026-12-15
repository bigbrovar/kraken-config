# Radarr prefers the x86 nodes

Date: 2026-12-15. Change: `configs/media-apps/radarr/manifests.yaml`, a
preferred node affinity for `kubernetes.io/arch: amd64`, the same block
Lidarr already has.

## Why

On 2026-12-15 heimdall warned that krakenarm02's SSD was running hot
(HostDiskHot, above 60 °C). It read 54 to 55 °C all evening, then 60 °C at
01:23 and 66 °C at 01:33 (Africa/Lagos), and stayed at 64 to 66 °C.

What was found on the node at 01:50:

- Load average about 21 on 4 cores. 47 MB of memory free, 256 of 511 MB
  swap in use. The node's memory limits add up to 106% of what it has.
- The SSD was being read at 25 to 53 MB/s without a break from 01:15, and
  hardly written (under 2 MB/s). Many processes were reading at once:
  Radarr, alloy, telegraf, the k3s agent, ombi, metrics-server. That is
  the picture of a node short of memory, reading its own programs back
  from disk again and again.
- Radarr ran on this node (no placement rule) and was the largest pod on
  it: about 650 Mi, and the top CPU user. Its log for those 50 minutes
  shows a library scan: 87 files probed with ffprobe and 561 import
  attempts, all over NFS from dune.
- Pods on the node missed their health checks: searxng restarted twice,
  metrics-server, the Longhorn CSI plugin and the MetalLB speaker
  restarted, ombi and alloy were not ready on and off.
- The nightly Longhorn backup ran at 01:00 and finished in 3 minutes,
  before the reading started. No Longhorn volume was rebuilding.

So the hot drive is a symptom: Radarr's scan on a 4 GB Pi left the node
without memory, and the SSD (a Kingston A400 in a USB case, 54 °C when
idle) was read flat out for over half an hour.

## What changed

Radarr now prefers an amd64 node (krakenlh01 to 03 have 8 GB). It is a
preference, not a rule, as for Lidarr: if no x86 node can take it, it
still runs on a Pi.

## What to expect on merge

ArgoCD syncs the `radarr` application by itself. The Deployment uses
`Recreate`, so Radarr stops and starts once, on an x86 node, a minute or
two of downtime. Its Longhorn volume (`radarr-config`, 10 Gi) moves with
it.

## Not changed, worth a look later

- ombi and exportarr also run on krakenarm02, and prowlarr on
  krakenarm01, with no placement rule.
- krakenarm02's memory limits are over 100% of its memory.
- The SSD idles at 54 to 55 °C, close to the 60 °C warning. krakenarm01's
  does too (55 to 56 °C). krakenarm03's idles at 42 °C. A fan or a
  better case for those two would give more margin.
- Radarr's log has 561 "Import failed, path does not exist" lines in 50
  minutes for folders under `/media/downloads`. That is its own problem
  and was not looked into.
