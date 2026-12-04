#!/usr/bin/env bash
set -euo pipefail

SHEET=${1:?usage: validate_samplesheet.sh samplesheet.csv}

log() {
    printf '[validate] %s\n' "$*" >&2
}

problems=0

if [[ ! -s "$SHEET" ]]; then
    log "samplesheet missing or empty: $SHEET"
    exit 65
fi

# Read columns by name, as in our Assignment 1 pipeline.
rows() {
    awk -F, '
        NR == 1 {
            n = split("sample_id condition replicate library_type r1_fastq r2_fastq", need, " ")
            for (i = 1; i <= NF; i++) col[$i] = i
            for (i = 1; i <= n; i++) {
                if (!(need[i] in col)) {
                    print "ERROR: missing column " need[i] > "/dev/stderr"
                    exit 65
                }
            }
            next
        }
        {
            print $col["sample_id"] "," \
                  $col["condition"] "," \
                  $col["replicate"] "," \
                  $col["library_type"] "," \
                  $col["r1_fastq"] "," \
                  $col["r2_fastq"]
        }
    ' "$SHEET"
}

# Check required columns before processing rows.
if ! rows > /dev/null; then
    log "samplesheet has missing required columns"
    exit 65
fi

while IFS=, read -r id cond rep lt r1 r2; do
    if [[ -z "$id" ]]; then
        log "a row has no sample_id"
        problems=$((problems + 1))
        continue
    fi

    if [[ "$r1" == s3://* ]]; then
        r1="$(dirname "$SHEET")/${r1##*/}"
    elif [[ "$r1" != /* ]]; then
        r1="$(dirname "$SHEET")/$r1"
    fi

    if [[ ! -s "$r1" ]]; then
        log "$id: R1 missing or empty: $r1"
        problems=$((problems + 1))
    elif ! gzip -t "$r1" 2>/dev/null; then
        log "$id: R1 is not a valid gzip file: $r1"
        problems=$((problems + 1))
    fi

    if [[ "$lt" == "paired" ]]; then
        if [[ -z "$r2" ]]; then
            log "$id: paired library is missing R2"
            problems=$((problems + 1))
        else
            if [[ "$r2" == s3://* ]]; then
                r2="$(dirname "$SHEET")/${r2##*/}"
            elif [[ "$r2" != /* ]]; then
                r2="$(dirname "$SHEET")/$r2"
            fi

            if [[ ! -s "$r2" ]]; then
                log "$id: R2 missing or empty: $r2"
                problems=$((problems + 1))
            elif ! gzip -t "$r2" 2>/dev/null; then
                log "$id: R2 is not a valid gzip file: $r2"
                problems=$((problems + 1))
            fi
        fi
    fi
done < <(rows)

duplicates=$(awk -F, 'NR > 1 {print $1}' "$SHEET" | sort | uniq -d)

if [[ -n "$duplicates" ]]; then
    log "duplicate sample_id: $duplicates"
    problems=$((problems + 1))
fi

if (( problems > 0 )); then
    log "validation failed with $problems problem(s)"
    exit 65
fi

log "validation passed"
