# fanya: the window keeps its haze, and History's rain total is honest

Date: 2026-12-17. Change: `configs/energy/fanya/manifests.yaml`, every
fanya image moves to `sha-7520155` (fanya pull requests #14 and #15).

## What changes

- The window on the Now page: dust haze is judged only with the sun well
  up and held through low sun and the night, and is drawn like harmattan.
  The beads of rain on the glass, which never appeared, now do.
- History: the rain total no longer says "0 mm" for stretches with no
  rain record; a clearer note when a reading has no detail; the note under
  History is in short paragraphs.

## The load Job is pinned too

`fanya-load-daily` ran `fanya:latest` while the app and the nightly rollup
ran a pinned build. It now runs the same `sha-7520155`, so all three are
the build that was reviewed. The daily log file in the image is unchanged.

## Checked

Before the merges, the branches ran on the laptop against the real
InfluxDB in headless Chrome: tonight's view read "Dust haze, calm", no
page errors.
