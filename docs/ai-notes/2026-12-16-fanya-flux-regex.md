# fanya: the live InfluxDB reads work again

Date: 2026-12-16. Change: `configs/energy/fanya/manifests.yaml`, the image
moves from `sha-4e88079` to `sha-4c27088` (fanya pull request #10).

## Why

Since go-live on 2026-12-05 every live InfluxDB read in fanya failed:
`compilation failed: error @1:157-1:158: invalid token for primary
expression: RPAREN`, about 18 times an hour. The topic filter's regex was
built in a JavaScript template literal, where `\/` is just `/`, so the
regex closed one slash early. The Now page kept working from MQTT; the
quiet topics (rain totals) and the 24 hour charts never filled from
InfluxDB.

No setting changes: the bucket and org defaults were right all along.

## Checked

Before the merge, the fixed queries were run against the real InfluxDB
from inside the running pod, with its own read-only token: HTTP 200, 23
topics. After this change applies, the pod's log should no longer show
"InfluxDB read failed" or "history read failed".
