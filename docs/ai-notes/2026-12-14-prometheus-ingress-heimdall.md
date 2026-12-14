# AI note: Prometheus ingress for heimdall (2026-12-14)

## What

- `infrastructure/kube-prometheus-stack/application.yaml`: Prometheus gets an
  Ingress at `prometheus.homelab.org.ng`, the same way Alertmanager has one
  (Traefik, websecure, wildcard certificate `wildcard-homelab-tls`).
- `configs/traefik/middlewares.yaml`: a new Middleware `heimdall-only`
  (`ipAllowList`, `172.42.0.20/32`), set on that Ingress beside the shared
  security headers.

## Why

heimdall's design (bigbrovar/infra-ansible, docs/heimdall-design.md,
"Cluster summary") reads a short named list of series from this Prometheus
through `/federate` once a minute: node readiness and resource summary,
deployments and pods that are not ready, restarts, and the cluster's firing
alerts. That feeds the status page (status.homelab.org.ng), which today only
sees the cluster from outside. heimdall's Grafana also adds this Prometheus
as a data source for drill-down. Until now Prometheus had no address outside
the cluster.

## Safety

- Only heimdall's address passes the allow-list. Traefik's Service has
  `externalTrafficPolicy: Local` (checked 2026-12-14), so it sees the real
  client address rather than a node address.
- The Prometheus custom resource has the admin API off and no remote-write
  receiver (checked 2026-12-14), so the endpoint is read-only.

## How to check after the merge

From heimdall, `https://prometheus.homelab.org.ng/-/ready` answers, and
`/federate` with `match[]=up{job="apiserver"}` returns three series. From
any other machine on the LAN the same URLs answer 403. The DNS name is added
in infra-ansible (AdGuard) in the matching pull request.
