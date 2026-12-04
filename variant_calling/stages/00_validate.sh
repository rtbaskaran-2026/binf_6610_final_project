#!/usr/bin/env bash
set -euo pipefail

# Stage 0 — validate the samplesheet and FASTQ inputs.

stage_validate() {
    local id cond rep lt r1 r2
    local problems=0

    log "validating samplesheet: $SHEET"

    if [[ ! -s "$SHEET" ]]; then
        log "ERROR: samplesheet missing or empty: $SHEET"
        problems=$((problems + 1))
    else
        while IFS=, read -r id cond rep lt r1 r2; do

            # R1 should not be empty
            if [[ ! -s "$r1" ]]; then
                log "ERROR: $id: R1 missing or empty: $r1"
                problems=$((problems + 1))

            # If R1 exists, verify that the gzip file is intact
            elif ! gzip -t "$r1" 2>/dev/null; then
                log "ERROR: $id: R1 is not a valid gzip file: $r1"
                problems=$((problems + 1))
            fi

            # R2 is required only for paired-end
            if [[ "$lt" == "paired" ]]; then
                if [[ -z "$r2" ]]; then
                    log "ERROR: $id: paired library is missing R2"
                    problems=$((problems + 1))
                elif [[ ! -s "$r2" ]]; then
                    log "ERROR: $id: R2 missing or empty: $r2"
                    problems=$((problems + 1))
                elif ! gzip -t "$r2" 2>/dev/null; then
                    log "ERROR: $id: R2 is not a valid gzip file: $r2"
                    problems=$((problems + 1))
                fi
            fi

        done < <(rows "$SHEET" "${SAMPLE:-}")

        # Check for duplicate sample IDs
        local duplicates
        duplicates=$(awk -F, 'NR > 1 {print $1}' "$SHEET" | sort | uniq -d)

        if [[ -n "$duplicates" ]]; then
            log "ERROR: duplicate sample_id: $duplicates"
            problems=$((problems + 1))
        fi
    fi

    if (( problems > 0 )); then
        log "ERROR: validation failed with $problems problem(s)"
        return 1
    fi

    log "validation passed"
}
