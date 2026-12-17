# fanya: History carries on past 2026-12-03

Date: 2026-12-17. Change: `configs/energy/fanya/manifests.yaml`, a new
CronJob `fanya-rollup-daily`, and the app image moves from `sha-4c27088` to
`sha-150e282` (fanya pull request #11), so the app and the job run the same
build.

## Why

The History page's daily log (`weather_daily` in the `solar_5m` bucket)
was a one-off Ecowitt export ending on 2026-12-03. Nothing added later
days, so History stopped there.

## What the CronJob does

Every night at 00:30 Lagos time it runs `tools/rollup_daily.js`: it builds
each whole day after the last one in `weather_daily` from the raw readings
in the `solar` bucket, and writes it. Its first run backfills 2026-12-04
onward. It uses `influxdb-auth`'s admin token, like `fanya-load-daily`;
a token limited to the two buckets would be better.

The app's own code did not change between the two images: #11 added only
the tool, its tests and docs.

## Checked

Before the merge, a dry run of the tool against the real InfluxDB from the
fanya pod: 13 rows, 2026-12-04 to 12-16. On 2026-11-26 to 12-03, where the
export also has rows, the temperature columns were identical and the
day's highest sunlight within 1.5 W/m2. The manifests pass a server-side
dry run.
