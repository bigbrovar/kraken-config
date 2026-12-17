# fanya: History shows today, live

Date: 2026-12-17. Change: `configs/energy/fanya/manifests.yaml`, the app
and the nightly rollup CronJob move from `sha-150e282` to `sha-d4dcfe9`
(fanya pull request #12).

## Why

History showed stored, finished days only, so it ended at yesterday. Now,
like Rana, it also reads the raw `solar` bucket: every day after the last
stored one, today included, is built when History is opened. Today is
marked "so far". No new secret: the app's read-only token reads `solar`.

## Checked

Before the merge, the branch ran on the laptop against the real InfluxDB
with the app's read-only token: today appeared as a partial row, in 0.7 s.
