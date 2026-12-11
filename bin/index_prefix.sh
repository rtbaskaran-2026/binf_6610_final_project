#!/usr/bin/env bash
# index_prefix.sh <folder>: print the bowtie2 index prefix of the one index under <folder>.
# The prefix comes from <prefix>.1.bt2 (or .1.bt2l for large indexes). Every index also has
# <prefix>.rev.1.bt2, which matches *.1.bt2 too, and find lists files in no fixed order, so the
# .rev files are skipped (on 11 December a Batch job picked GRCh38_noalt_as.rev and failed).
# Fails when the folder holds no index or more than one.
set -euo pipefail
dir="${1:?usage: index_prefix.sh <folder>}"
prefixes="$(find "$dir" \( -name '*.1.bt2' -o -name '*.1.bt2l' \) ! -name '*.rev.1.bt2*' \
            | sed -E 's/\.1\.bt2l?$//' | sort -u)"
[ -n "$prefixes" ] || { echo "ERROR: no <prefix>.1.bt2 file under $dir" >&2; exit 1; }
if [ "$(printf '%s\n' "$prefixes" | wc -l)" -ne 1 ]; then
  echo "ERROR: more than one bowtie2 index under $dir:" >&2
  printf '  %s\n' "$prefixes" >&2
  exit 1
fi
printf '%s\n' "$prefixes"
