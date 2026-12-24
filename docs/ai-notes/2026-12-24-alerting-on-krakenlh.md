# The cluster's alerting stays on krakenlh01 to 03 (2026-12-24)

## What
`infrastructure/kube-prometheus-stack/application.yaml`: Alertmanager and Prometheus get a second `nodeSelector`,
`node.longhorn.io/create-default-disk: "true"`. Only krakenlh01, 02 and 03 carry that label.

## Why
`2026-12-23-monitoring-off-the-pis.md` rests on the three krakenlh machines being the only amd64 ones that take
ordinary pods. Three new workers, krakenvm01 to 03, end that. They are amd64 VMs, all on the Proxmox host pve2, which
has a history of going down. The rule that keeps the two Alertmanagers apart only sees three separate nodes, so both
could land on pve2 and go down with it.

Grafana is left as it is: losing it for a while loses no alert, and Kubernetes can move it.

## What happens at sync
Alertmanager (one after the other) and Prometheus restart, on the same three machines as today. A gap of a minute or
so in the cluster's graphs.

## Worth knowing
Other apps with two copies (traefik, rana) may also have both on pve2. Traefik only prefers separate nodes. If that
matters, label the workers with their machine and spread by it.

## Check after sync
    kubectl -n monitoring get pods -o wide | grep -E 'alertmanager-kube|prometheus-kube'   # all on krakenlh*

## Undo
Remove the two lines.
