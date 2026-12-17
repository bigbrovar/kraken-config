# fanya: History shows the readings in detail when zoomed in

Date: 2026-12-17. Change: `configs/energy/fanya/manifests.yaml`, the app
and the nightly rollup CronJob move from `sha-d4dcfe9` to `sha-2d479b5`
(fanya pull request #13).

## What changes

Zoomed into 62 days or less from 16 November 2026 on, the History graph
draws the readings themselves: every minute from the raw `solar` bucket,
every 5 minutes or hourly from `solar_5m`. New endpoint `/api/detail`,
behind the same human check and rate limit as `/api/daily`. No new
secret: the app's read-only token reads both buckets.

## Checked

Before the merge, the branch ran on the laptop against the real InfluxDB
and was driven in headless Chrome: no page errors; 5-minute points match
the raw minutes.
