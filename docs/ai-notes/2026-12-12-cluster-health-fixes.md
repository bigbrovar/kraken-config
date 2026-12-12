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

**My first fix was wrong, and this section has been corrected.** PR #234 widened an
`ignoreDifferences` rule for `.spec.conversion`, on the theory that a webhook
kept writing that field. The app stayed OutOfSync after the merge.

- **Real cause:** CRD state left over from before Longhorn 1.10. The 1.10.5
  chart has no conversion webhook and serves only `v1beta2`. The upgrade
  (2026-11-28) removed the `longhorn-conversion-webhook` service, but five live
  CRDs (`backingimages`, `backuptargets`, `engineimages`, `nodes`, `volumes`)
  still had `conversion.strategy: Webhook` pointing at it. `backingimages` and
  `backuptargets` also still listed `v1beta1`. ArgoCD's apply of those two was
  rejected 5 times (`spec.conversion.strategy: Required value`), and it then
  stopped retrying.
- **Fix, part 1 (cluster, one time, done with your approval):** `kubectl patch`
  on the five CRDs: `conversion` set to `{strategy: None}`, and the `v1beta1`
  entry removed where present. This was safe because every CRD's
  `status.storedVersions` was `["v1beta2"]` only, and `v1beta1` was not served.
  Backups of the five CRDs as they were before were saved to the session's
  temporary scratchpad (`crd-backup/`). After the patch, all Longhorn objects
  read back normally (17 attached and 7 detached volumes, as before).
- **Then:** those two CRDs still had `helm.sh/chart: longhorn-1.9.2` labels,
  because the 1.10.5 apply had never succeeded. ArgoCD does not auto-retry a
  revision that already failed, so I triggered one ArgoCD sync of the app as
  defined in git. It succeeded: `longhorn` is Synced and Healthy, and both
  CRDs are at 1.10.5.
- **Fix, part 2 (this repo):** removed `ignoreDifferences` (and
  `RespectIgnoreDifferences`) from the Longhorn app. The live CRDs now match the
  chart, so the rule would only hide real drift.
- **Why it couldn't be done in git:** a server-side apply from ArgoCD cannot
  remove fields that were set before, and the API rejects the half-removed
  state. The cleanup had to be a one-time patch.

## Follow-ups after merging #234

- **Reloader didn't restart Telegraf on the first rollout.** The ConfigMap
  change and the Reloader annotation arrived in the same sync, so the
  Deployment wasn't on Reloader's watch list yet when the ConfigMap changed. I
  ran `kubectl rollout restart deploy/telegraf` once. Later config changes
  will restart it automatically.
- **Confirmed live:** the CoreDNS HPA is at 2 replicas, on krakenarm01 and
  krakenarm03, with the PDB allowing 1 disruption. Telegraf started with the
  Starlark processor, received the retained text topics on connect, and logged
  no errors; InfluxDB logged no write errors.

## Found but left alone (need a human decision)

- **`kraken-master-2` is cordoned** (SchedulingDisabled) while its etcd runs
  normally. If that wasn't intended: `kubectl uncordon kraken-master-2`.
- **7 detached Longhorn volumes** with no running app: `test-pvc`,
  `radarr-config`, `bazarr-config`, `readarr-config`, `overseerr-config` and
  two `checkrr-data`. Deleting them destroys data, so that is your call.
- Old restart counts (reflector 192, kube-vip, metallb) all date from 14 days
  ago or more and line up with node reboots. Nothing is crashing now.
