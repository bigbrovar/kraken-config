# Node exporter reads drive health, and carries the node name

Date: 2026-12-14. Change: `infrastructure/kube-prometheus-stack/application.yaml`,
values for the `prometheus-node-exporter` subchart (4.49.1, in
kube-prometheus-stack 79.4.0).

## Why

The owner asked for drive health on every machine with a drive. Until now
the cluster's Prometheus had SMART data only for pve and centauri, which
are not cluster nodes. The physical nodes (krakenhp00, krakenlh01 to 03,
krakenarm01 to 03) had NVMe temperatures from hwmon and nothing else.

## What changed

- On each physical node, kraken-k3s-ansible `playbooks/disk-health.yml`
  installs Debian's `prometheus-node-exporter-collectors` (the role is
  infra-ansible's `smart_collectors`). Its timers write
  `smartmon.prom` and `nvme.prom` to `/var/lib/prometheus/node-exporter`
  every 15 minutes.
- node-exporter reads that folder:
  `--collector.textfile.directory=/host/root/var/lib/prometheus/node-exporter`.
  The chart mounts the node's `/` at `/host/root` already
  (`hostRootFsMount.enabled: true` by default), so no new volume.
- `extraArgs` replaces the chart's default list, so its two defaults
  (filesystem mount points and types to skip) are repeated as they are in
  79.4.0. Check them again when the chart is upgraded.
- A `nodename` relabeling was added in #251 and removed again the same
  day: it never reached the cluster. This Application has
  `ignoreDifferences` on every ServiceMonitor's
  `/spec/endpoints/0/relabelings` with `RespectIgnoreDifferences=true`
  (there since the stack was added), so ArgoCD skips relabelings and the
  node-exporter ServiceMonitor stayed at generation 1. heimdall reads each
  node's name from `node_uname_info` instead (node_exporter's own series,
  `nodename` next to `instance`). Lesson: to change a ServiceMonitor's
  relabelings here, that ignore entry has to change first.
- The VM nodes (kraken-master-1 and 2) have no drives; kraken-k3s-ansible
  #26 gives them the empty folder. Until then node-exporter could not read
  it there and `NodeTextFileCollectorScrapeError` fired for both.

## Found in the audit the same day

- Debian 12's `prometheus-node-exporter-collectors` depends on
  `prometheus-node-exporter`, so apt installed Debian's node_exporter on
  the seven physical nodes. It failed to start, because this chart's
  node-exporter pod holds port 9100 on the host network, but it was
  enabled: after a reboot it could take the port first and the pod would
  crash-loop. kraken-k3s-ansible #26 with infra-ansible #76 stops and
  masks it. If a node-exporter pod ever crash-loops on "address already in
  use", check `systemctl status prometheus-node-exporter` on that node.
- Debian's SMART timer needs a `/dev/sd*`; krakenhp00 has only an NVMe, so
  a drop-in adds `/dev/nvme*`.
- smartctl also reports Longhorn's iSCSI volumes (`type="scsi"`). They are
  left out on heimdall. Longhorn was checked after the first runs: all
  attached volumes healthy, no kernel errors.
- The textfile folder also carries `nvme.prom`. The apt, ipmitool and
  mellanox collectors are turned off.

## Who uses it

heimdall federates `smartmon_device_smart_healthy`,
`smartmon_temperature_celsius_raw_value`, `smartmon_smartctl_run`,
`smartmon_device_info`, NVMe `node_hwmon_temp_celsius` and
`node_uname_info` (type `scsi`, Longhorn's iSCSI volumes, left out) and
alerts on
them (infra-ansible `monitoring/rules/heimdall.yml`: HostDiskHot,
HostNvmeHot, HostDiskSmartFailing, HostDiskSmartStale). The cluster's own
Alertmanager gets no new rules, so nothing alerts twice.

## Check after sync

    curl -s -G https://prometheus.homelab.org.ng/api/v1/query \
      --data-urlencode 'query=count by (instance) (smartmon_device_smart_healthy{type!="scsi"})'

Only heimdall can reach that address (ipAllowList `heimdall-only`).
A node whose USB bridge does not pass SMART through has no
`smartmon_device_smart_healthy` series; that is a hardware limit, not a
fault.
