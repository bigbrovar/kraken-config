#!/bin/sh
# beets run for the music library. Usage: run.sh dryrun | write
#
# dryrun: match every album folder against MusicBrainz and apply the house
#         rules, in the beets database only (/data/library.db). The music is
#         mounted read-only. Ends with a report in /data/report-<date>/.
# write:  write the database's tags into the files (`beet write`). Needs a
#         finished dry run; changes nothing else.
set -eu
MODE="${1:?usage: run.sh dryrun|write}"
export BEETSDIR=/data
export PYTHONPATH=/opt/beets
export PATH="/opt/beets/bin:$PATH"
cp /beets/config/config.yaml /data/config.yaml

case "$MODE" in
dryrun)
  # Album folders in both music shares. `incremental` skips folders a
  # previous run already imported, so an interrupted run can be restarted.
  beet import /media/Music /media/Music-2
  # The house rules start from the original tags every run: unmatched
  # albums are read again from their files, matched ones are refreshed
  # from MusicBrainz once per change of the matching settings (MBSYNC).
  beet homelab-reset
  MBSYNC=2  # artist_credit, per_disc_numbering
  if [ "$(cat /data/.mbsync 2>/dev/null)" != "$MBSYNC" ]; then
    beet mbsync -W -M data_source:MusicBrainz
    echo "$MBSYNC" > /data/.mbsync
  fi
  beet homelab-prep
  beet ftintitle
  beet homelab-genre
  OUT="/data/report-$(date +%Y%m%d-%H%M)"
  beet homelab-report "$OUT"
  cat "$OUT/summary.txt"
  echo "dry run done; report in $OUT"
  ;;
write)
  test -s /data/library.db || { echo "no dry run database in /data"; exit 1; }
  # Fingerprinting is not needed to write tags.
  beet -P chroma write
  echo "tags written"
  ;;
*)
  echo "unknown mode $MODE"; exit 1 ;;
esac
