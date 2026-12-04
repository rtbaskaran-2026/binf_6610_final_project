#!/usr/bin/env bash
set -euo pipefail

# STAGE 8 — generate QC report
stage_qc_report() {
    log "generating cohort QC report"

    multiqc \
        -q \
        -o "$REPORT" \
        "$QC" "$LOG" \
        2> "$LOG/multiqc.log"

    if [[ ! -s "$REPORT/multiqc_report.html" ]]; then
        log "ERROR: MultiQC produced no report"
        return 1
    fi

    log "cohort QC report complete"
}
