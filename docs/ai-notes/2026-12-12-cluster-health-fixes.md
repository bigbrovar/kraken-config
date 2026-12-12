# AI note: cluster health fixes (2026-12-12)

Written by Claude (Claude Code) after a full health check of kraken, done on
request. This note says what changed in this repo, why, how each change was
checked, and what was found but deliberately left alone.

## What the health check found

Every pod was Running or Completed, all workloads at full replicas, no Warning
events, no unbound PVCs, no node pressure. InfluxDB itself was clean: no errors
in 48h, `influx ping` OK, 9.9G of 20G used. The problems were around it.

## Changes

### 1. Telegraf: stop the hourly parse errors

- **File:** `configs/energy/telegraf/manifests.yaml`
- **Symptom:** about 8 errors a day like
  `E! [inputs.mqtt_consumer] Error in plugin: strconv.ParseFloat: parsing "Solar": invalid syntax`.
- **Cause:** Telegraf reads all of `helio/#` as floats. The Node-RED forecast
  flow (not in this repo) publishes two text topics there, retained:
  `helio/solar/forecast/forecast_label` (for example "High Solar") and
  `helio/solar/forecast/timestamp`. Those messages were already being dropped,
  with an error each time.
- **Fix:** `data_type = "auto_float"` plus a Starlark processor that drops any
  reading that is still text. Numbers are stored exactly as before (float field
  `value`), so the InfluxDB schema is unchanged and there is no field type
  conflict. The data that reaches InfluxDB is the same as before; only the
  errors go away. Nothing is lost: `forecast_severity` already carries the
  level as a number.
- **Also:** added the Reloader annotation
  `configmap.reloader.stakater.com/reload: "telegraf-config"`. The config is
  mounted with `subPath`, which never updates in a running pod, so before this
  a config change needed a manual restart.
- **Checked:** ran the full new config with `telegraf --test` inside the
  running Telegraf pod (1.29.5) against the live broker: it connected, received
  952 metrics including the retained text topics, and logged no errors. A
  separate test confirmed `42.5` and `7` come out as floats and text is dropped.
- **Better long-term fix (not done):** have the Node-RED flow publish text
  under a non-`helio/` prefix, the way deye-m220-local-control already does with
  `MQTT_TEXT_PREFIX=deye`. After that the processor could go.

### 2. CoreDNS: run at least two replicas

- **Files:** `configs/coredns/manifests.yaml`,
  `infrastructure/coredns-ha/application.yaml` (new ArgoCD app `coredns-ha`)
- **Cause:** k3s runs one CoreDNS replica. It was on `krakenarm01` (a Pi). If
  that node is slow or rebooting, all cluster DNS fails. jellyseerr's last
  restart (2026-12-11) came right after a run of `getaddrinfo EAI_AGAIN`
  errors, which fits that.
- **Fix:** an HPA (min 2, max 4, 70% CPU) and a PDB (`minAvailable: 1`), both
  separate objects beside the k3s add-on.
- **Why not edit the Deployment:** k3s owns it and re-applies it from
  `/var/lib/rancher/k3s/server/manifests/coredns.yaml`. Its applied spec does
  not include `replicas` (checked via the `objectset.rio.cattle.io/applied`
  annotation), so k3s leaves the count alone and the HPA can own it. The add-on
  already has a hostname topology spread with `DoNotSchedule`, so the two
  replicas land on different nodes. Disabling the add-on and running CoreDNS
  from a Helm chart would also work, but is a much bigger change for the same
  result.
- **Checked:** server-side dry run of all three objects. metrics-server is
  working (`kubectl top` answers), and CoreDNS has a CPU request (100m), so
  the HPA has what it needs.

### 3. Longhorn: clear the permanent OutOfSync

- **File:** `infrastructure/longhorn/application.yaml`
- **Cause:** Longhorn's conversion webhook writes `.spec.conversion` into its
  CRDs after install. The app ignored that field on seven CRDs by name, but
  `backingimages` and `backuptargets` were not on the list. Those two were the
  only OutOfSync resources, and their live `conversion` block matches the
  CRDs that were ignored.
- **Fix:** one `ignoreDifferences` rule for `.spec.conversion` on every CRD in
  the app, replacing the eight rules (the old caBundle rule is covered by it).
- **Not yet confirmed:** there is no argocd CLI here to view the diff itself.
  The cause is inferred from the matching fields. Check that `longhorn` shows
  Synced after the merge.

## Found but left alone (need a human decision)

- **`kraken-master-2` is cordoned** (SchedulingDisabled) while its etcd runs
  normally. If that wasn't intended: `kubectl uncordon kraken-master-2`.
- **7 detached Longhorn volumes** with no running app: `test-pvc`,
  `radarr-config`, `bazarr-config`, `readarr-config`, `overseerr-config` and
  two `checkrr-data`. Deleting them destroys data, so that is your call.
- Old restart counts (reflector 192, kube-vip, metallb) all date from 14 days
  ago or more and line up with node reboots. Nothing is crashing now.
