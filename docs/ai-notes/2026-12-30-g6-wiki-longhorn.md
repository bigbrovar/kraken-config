# G6 wiki moves from dune (NFS) to Longhorn (2026-12-30)

## Why
- The live wiki and its assistant were served over NFS from dune. When dune is down, so is the wiki.
- Publishing copied about 9,000 small files one by one to dune: 10 to 20 minutes for a change of one page.

## Step 1 (this change): the new setup beside the old one
`configs/car/g6-wiki/site.yaml`: PVC `g6-site-data` (Longhorn, 10 Gi, 2 copies, in the default nightly and weekly backups) and one pod
`g6-site` with three containers: Caddy, the assistant, and an idle `publish` container. Nothing leads to it yet: the ingress and
both Services still use the old pods, so the live wiki is not touched.

- **One pod instead of two:** a Longhorn volume (ReadWriteOnce) is mounted by one node at a time. RWX would put an NFS server in between again.
- **Publishing:** the wiki repo's `pipeline/publish.py` compares checksums, packs only the new files and sends them with `kubectl exec` into the
  `publish` container. The pod checks every file before the release goes live. Content only: no setting of the cluster is changed that way.
- **Rolling back:** `python3 -I pipeline/publish.py --back` in the wiki repo.
- **If a node fails:** the pod starts on another one when Kubernetes lets go of the volume, which takes some minutes.

## Test of the new pod, 2026-12-30
First publish of all 9,083 files (980 MB): 3.5 minutes. A second one with nothing changed: 10 seconds. 5,282 files (every page, and a part of the
pictures) read back from the pod: all identical to the build. Assistant healthy, notes folder writable, the rest read-only for it.

## Step 2 (own PR)
The Services `g6-wiki` and `g6-assistant` lead to the pod `g6-site`; the old Deployments, their ConfigMap and network policy, and the NFS
volumes `truenas-car-pv` and `truenas-car-rw-pv` go. The files on dune stay: the originals live there, and the notes inbox was empty.

## Check
    kubectl -n car get pods,pvc
    kubectl -n car port-forward deploy/g6-site 8080:8080      # then http://localhost:8080/
