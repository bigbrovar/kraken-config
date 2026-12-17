# AI note: kora-web is deployed by its build tag (2026-12-17)

Written by Claude (Claude Code), on request.

## Why

kora-web was deployed as `ghcr.io/bigbrovar/kora-web:latest` with
`imagePullPolicy: Always` (2026-12-16-kora-web.md). That pulls only when a pod
starts, and nothing restarts the pod when `latest` moves. On 2026-12-17 the
pod still ran the build of 2026-12-16 (digest `sha256:5eb48112…`) while
`latest` was `sha256:30a57c60…`, the build with the Now Playing fix
(kora-web PR 15). The owner chose to deploy each build by its tag, as fanya
does.

## What changed

`configs/media-apps/kora-web/manifests.yaml`: image
`ghcr.io/bigbrovar/kora-web:sha-d78a0a5` (kora-web main at the merge of PR
15), with fanya's comment on how to roll out the next build.

## Verified

- The tag exists on GHCR and has the same digest as `latest` at the time,
  `sha256:30a57c60…`, pulled anonymously.

## After merging

ArgoCD rolls the Deployment out by itself. Check:
`kubectl -n media get pod -l app=kora-web` shows a new pod, and its image is
`sha-d78a0a5`.
