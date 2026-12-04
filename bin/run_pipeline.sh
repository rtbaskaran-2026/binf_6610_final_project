#!/usr/bin/env bash
# run_pipeline.sh: the 13-stage chip-gr pipeline in one command (SCRUM3-39 / SCRUM3-27).
# Runs the same way on a laptop, in GitHub Actions and as one AWS Batch job.
#
#   bash bin/run_pipeline.sh --input <dir|s3://..> --output <dir|s3://..> \
#        (--fasta <ref.fa> | --index <bowtie2 prefix> | --index-archive <zip path|s3://..>) \
#        [--gtf <annotation.gtf[.gz]>] [--genome-size hs] [--threads 2] [--strict] [--dry-run]
#
# --input   folder holding samplesheet.csv and the FASTQ files (fastq_1 paths are relative to it)
# --output  results folder; an s3:// path is uploaded with `aws s3 sync` when the run ends
# Stages whose script is not in bin/ yet are skipped with a warning (see HOOKS); --strict makes
# a missing script an error, so use it once every stage has landed.
set -euo pipefail

BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCHEMA="$BIN/../schemas/stat_tables.json"

INPUT="" OUTPUT="" FASTA="" INDEX="" INDEX_ARCHIVE="" GTF=""
SAMPLESHEET_NAME="samplesheet.csv" GENOME_SIZE="hs" THREADS=2
WORK="${WORKDIR:-/work}" STRICT=0 DRY=0

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
while [ $# -gt 0 ]; do
  case "$1" in
    --input) INPUT="$2"; shift 2;;
    --output) OUTPUT="$2"; shift 2;;
    --samplesheet) SAMPLESHEET_NAME="$2"; shift 2;;
    --fasta) FASTA="$2"; shift 2;;
    --index) INDEX="$2"; shift 2;;
    --index-archive) INDEX_ARCHIVE="$2"; shift 2;;
    --gtf) GTF="$2"; shift 2;;
    --genome-size) GENOME_SIZE="$2"; shift 2;;
    --threads) THREADS="$2"; shift 2;;
    --workdir) WORK="$2"; shift 2;;
    --strict) STRICT=1; shift;;
    --dry-run) DRY=1; shift;;
    -h|--help) usage 0;;
    *) echo "ERROR: unknown option $1" >&2; usage 1;;
  esac
done
# AWS Batch parameters cannot be empty, so "none" means "not given".
for v in FASTA INDEX INDEX_ARCHIVE GTF; do [ "${!v}" = "none" ] && printf -v "$v" ''; done
[ -n "$INPUT" ] && [ -n "$OUTPUT" ] || { echo "ERROR: --input and --output are required" >&2; usage 1; }
[ -n "$FASTA$INDEX$INDEX_ARCHIVE" ] || { echo "ERROR: give --fasta, --index or --index-archive" >&2; usage 1; }

log()  { printf '\n=== %s ===\n' "$*"; }
run()  { echo "+ $*"; [ "$DRY" -eq 1 ] || "$@"; }

# The public bowtie2 index bucket is in us-east-1, which our AWS project refuses to sign for.
# Only that bucket is read without signing; our own buckets are always signed.
s3cp() {  # s3cp <src> <dst>
  local extra=()
  case "$1" in s3://genome-idx/*) extra=(--no-sign-request);; esac
  run aws s3 cp "${extra[@]}" "$1" "$2"
}
fetch() {  # fetch <path|s3://..> <dest dir>  -> echoes the local path
  case "$1" in
    s3://*) mkdir -p "$2"; s3cp "$1" "$2/" >&2; echo "$2/$(basename "$1")";;
    *) echo "$1";;
  esac
}

mkdir -p "$WORK"
case "$OUTPUT" in s3://*) OUT="$WORK/out"; UPLOAD="$OUTPUT";; *) OUT="$OUTPUT"; UPLOAD="";; esac
mkdir -p "$OUT"

# Upload whatever exists when the run ends, success or not, so a failed job can still be read.
# A failed upload fails the job: a run whose results never reached S3 must not report success.
finish() {
  code=$?
  if [ -n "$UPLOAD" ] && [ "$DRY" -eq 0 ]; then
    echo "Uploading results to $UPLOAD"
    if ! aws s3 sync "$OUT" "$UPLOAD" --only-show-errors; then
      echo "ERROR: upload of results to $UPLOAD failed" >&2
      [ "$code" -ne 0 ] || code=1
    fi
  fi
  [ "$code" -eq 0 ] && echo "PIPELINE SUCCEEDED" || echo "PIPELINE FAILED (exit $code)" >&2
  exit "$code"
}
trap finish EXIT

# ---------- inputs ----------
log "Fetching inputs"
case "$INPUT" in
  s3://*) IN="$WORK/input"; mkdir -p "$IN"; run aws s3 sync "$INPUT" "$IN" --only-show-errors;;
  *) IN="$INPUT";;
esac
SHEET="$IN/$SAMPLESHEET_NAME"
[ "$DRY" -eq 1 ] || [ -f "$SHEET" ] || { echo "ERROR: samplesheet not found: $SHEET" >&2; exit 1; }

if [ -n "$GTF" ]; then GTF="$(fetch "$GTF" "$WORK/ref")"; fi

if [ -n "$INDEX_ARCHIVE" ]; then
  log "Fetching bowtie2 index"
  ARCH="$(fetch "$INDEX_ARCHIVE" "$WORK/index")"
  run unzip -q -o "$ARCH" -d "$WORK/index"
  if [ "$DRY" -eq 1 ]; then INDEX="$WORK/index/PREFIX"
  else
    first="$(find "$WORK/index" -name '*.1.bt2' | head -n1)"
    [ -n "$first" ] || { echo "ERROR: no *.1.bt2 file in $INDEX_ARCHIVE" >&2; exit 1; }
    INDEX="${first%.1.bt2}"
  fi
elif [ -z "$INDEX" ]; then
  log "Building bowtie2 index from $FASTA"
  FASTA="$(fetch "$FASTA" "$WORK/ref")"
  mkdir -p "$WORK/index"
  run bowtie2-build --threads "$THREADS" "$FASTA" "$WORK/index/ref" > "$WORK/index/bowtie2-build.log"
  INDEX="$WORK/index/ref"
fi

# ---------- the 13 stages ----------
# HOOKS: stages whose scripts are written by other tickets. Each is called as
#   <script> <outdir> <samplesheet> <gtf> <threads>
# and reads/writes the standard layout below (see docs/README_SCRUM3-27.md).
hook() {  # hook <stage label> <script name>
  local label="$1" name="$2" path="$BIN/$2"
  log "$label"
  if [ ! -f "$path" ]; then
    echo "WARNING: $name not in bin/ yet: stage skipped" >&2
    [ "$STRICT" -eq 0 ] || { echo "ERROR: --strict and $name is missing" >&2; exit 1; }
    return 0
  fi
  case "$name" in
    *.py) run python "$path" "$OUT" "$SHEET" "$GTF" "$THREADS";;
    *)    run bash   "$path" "$OUT" "$SHEET" "$GTF" "$THREADS";;
  esac
}

log "1  Validate the samplesheet";            run python "$BIN/validate_samplesheet.py" "$SHEET"
log "2  FastQC + fastp";                       run python "$BIN/preprocess.py" "$SHEET" "$OUT/preprocessing" --threads "$THREADS"
log "3  bowtie2 alignment";                    run python "$BIN/align.py" "$SHEET" "$OUT/preprocessing/trimmed" "$INDEX" "$OUT/alignment" --threads "$THREADS"
log "4  samtools sort / markdup / filter";     run python "$BIN/filter_alignments.py" "$SHEET" "$OUT/alignment/sam" "$OUT/filtered" --threads "$THREADS" --cleanup-sam
log "5  deepTools coverage tracks (CPM)";     run python "$BIN/coverage_tracks.py" "$OUT/filtered/bam" "$OUT/coverage"
log "6  MACS3 peaks (q < 0.01)";               run python "$BIN/call_peaks.py" "$SHEET" "$OUT/filtered/bam" "$OUT/peaks" --genome-size "$GENOME_SIZE"
log "7-8  Consensus peaks + featureCounts";    run python "$BIN/consensus_counts.py" --samplesheet "$SHEET" --peaks-dir "$OUT/peaks" --bam-dir "$OUT/filtered/bam" --outdir "$OUT/consensus" --threads "$THREADS"
log "10  PyDESeq2 (library-size scaling)";    run python "$BIN/differential_binding.py" --counts "$OUT/consensus/counts.tsv" --samplesheet "$SHEET" --library-sizes "$OUT/consensus/library_sizes.tsv" --outdir "$OUT/stats"
# Step 9 runs after step 10 so it can also write an annotated copy of de_results.tsv.
log "9  Nearest gene (GENCODE TSS)"
if [ -n "$GTF" ]; then
  run python "$BIN/nearest_gene.py" --peaks "$OUT/consensus/consensus_peaks.bed" --gtf "$GTF" --de-results "$OUT/stats/de_results.tsv" --outdir "$OUT/annotation"
else
  echo "WARNING: no --gtf given: nearest-gene stage skipped" >&2
  [ "$STRICT" -eq 0 ] || { echo "ERROR: --strict needs --gtf" >&2; exit 1; }
fi
log "11  PCA + table checks";                 run python "$BIN/pca_ips.py" --counts "$OUT/consensus/counts.tsv" --size-factors "$OUT/stats/size_factors.tsv" --outdir "$OUT/stats"
run python "$BIN/validate_stat_tables.py" --results-dir "$OUT/stats" --counts "$OUT/consensus/counts.tsv" --schema "$SCHEMA"
hook "11  Signal around gained peaks"          signal_profile.sh
hook "12  MEME SEA motifs"                     find_motifs.sh
hook "13  MultiQC"                             run_multiqc.sh
