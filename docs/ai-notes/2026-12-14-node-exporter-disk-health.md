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
- A `nodename` label from `__meta_kubernetes_pod_node_name` on every
  node-exporter series (the chart's own commented example). It adds a label
  and changes nothing else; `instance` stays `IP:9100`, so existing
  dashboards and recording rules keep working. Series get a new identity
  once, so graphs show a join at the time of the sync.

## Who uses it

heimdall federates `smartmon_device_smart_healthy`,
`smartmon_temperature_celsius_raw_value`, `smartmon_smartctl_run`,
`smartmon_device_info` and NVMe `node_hwmon_temp_celsius` and alerts on
them (infra-ansible `monitoring/rules/heimdall.yml`: HostDiskHot,
HostNvmeHot, HostDiskSmartFailing, HostDiskSmartStale). The cluster's own
Alertmanager gets no new rules, so nothing alerts twice.

## Check after sync

    curl -s -G https://prometheus.homelab.org.ng/api/v1/query \
      --data-urlencode 'query=count by (nodename) (smartmon_device_smart_healthy)'

Only heimdall can reach that address (ipAllowList `heimdall-only`).
A node whose USB bridge does not pass SMART through has no
`smartmon_device_smart_healthy` series; that is a hardware limit, not a
fault.
