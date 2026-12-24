# Monitoring off the Raspberry Pis, and two Alertmanagers (2026-12-23)

## What
`infrastructure/kube-prometheus-stack/application.yaml`:
- **Alertmanager:** `replicas: 2`, `podAntiAffinity: hard` (the two never share a machine), and
  `nodeSelector: kubernetes.io/arch: amd64`.
- **Prometheus:** the same `nodeSelector`. It already runs on krakenlh02, so it only restarts.
- **Grafana:** the same `nodeSelector`, and a rolling update with `maxSurge: 0` and `maxUnavailable: 1`, so the old
  pod stops before the new one starts and its volume can follow it.

The amd64 machines that take ordinary pods are krakenlh01, krakenlh02 and krakenlh03. The three control-plane
machines are amd64 too, but tainted, so nothing lands there.

## Why
On 2026-12-23 the owner unplugged krakenarm03's network cable as a test. The cluster's only Alertmanager was
running on it. For 52 minutes the cluster could send no alert of its own, and heimdall's AI diagnosis, which then
needed both Alertmanagers, diagnosed nothing for 35 of them. The pod was not moved: Kubernetes does not start a
StatefulSet pod elsewhere while its node is only "NotReady", because it cannot know the old one has stopped.

Two replicas fix that without anyone stepping in: Prometheus sends every alert to both, they share silences and
what has been notified between them, and send each notification once. Either can be lost.

The Pis have 4 GB and are the nodes that drop out (krakenarm02 and krakenarm03, several times in nine days,
tests included). Grafana was on krakenarm02.

## What happens at sync
- **Alertmanager:** the operator rolls the StatefulSet. A second volume (10 Gi, Longhorn) is made for the new
  replica. The first replica restarts on an amd64 machine with its existing volume, so silences are kept.
  A notification may be repeated once while the two find each other.
- **Grafana:** stops, then starts on an amd64 machine with its volume. Away for a minute or two.
- **Prometheus:** its pod restarts to take the new setting: a gap of a minute or so in the cluster's graphs.

## Not changed
- Loki (`loki-stack`), on krakenlh03, also a single replica: not part of this chart.
- kube-state-metrics and the operator: no volume, so Kubernetes restarts them elsewhere by itself after about
  five minutes.
- With only one of the three krakenlh machines left, the second Alertmanager would wait as "Pending". That is the
  intent: two on one machine protect against nothing.

## Check after sync
    kubectl -n monitoring get pods -o wide | grep -E 'alertmanager|grafana|prometheus-kube'   # none on krakenarm*, two alertmanagers on two machines
    kubectl -n monitoring get pvc | grep alertmanager                                        # two, both Bound

## Correction, the same evening
The first version set Grafana's `deploymentStrategy` to `Recreate`. The sync applied Alertmanager and Prometheus,
and failed on Grafana: `spec.strategy.rollingUpdate: Forbidden: may not be specified when strategy type is
'Recreate'`. ArgoCD applies server-side, which changes `type` and leaves the `rollingUpdate` values the cluster had
filled in, and the two are not allowed together. Grafana kept running on krakenarm02 the whole time. The strategy
is now a rolling update with `maxSurge: 0`, which behaves the same for one pod and needs no field removed.
