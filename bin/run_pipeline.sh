#!/usr/bin/env bash
# run_pipeline.sh: the whole chip-gr pipeline in one command (SCRUM3-39 / SCRUM3-27).
# Runs the same way on a laptop, in GitHub Actions and as one AWS Batch job.
#
#   bash bin/run_pipeline.sh --input <dir|s3://..> --output <dir|s3://..> \
#        --fasta <genome.fa[.gz]> [--index <bowtie2 prefix> | --index-archive <zip|s3://..>] \
#        --gtf <annotation.gtf[.gz]> --motifs <motifs.meme> \
#        [--genome-size hs] [--threads 2] [--min-ips N] [--strict] [--dry-run]
#
# --input   folder holding samplesheet.csv and the FASTQ files (fastq_1 paths are relative to it)
# --output  results folder; an s3:// path is uploaded with `aws s3 sync` when the run ends
# --fasta   genome sequence: builds the bowtie2 index when no --index/--index-archive is given,
#           and is needed for the motif sequences (pooled peaks + SEA)
# A stage whose input (--fasta, --gtf, --motifs) is not given is skipped with a warning;
# --strict makes that an error, so every stage must run (CI uses --strict).
set -euo pipefail

BIN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCHEMA="$BIN/../schemas/stat_tables.json"

INPUT="" OUTPUT="" FASTA="" INDEX="" INDEX_ARCHIVE="" GTF="" MOTIFS=""
SAMPLESHEET_NAME="samplesheet.csv" GENOME_SIZE="hs" THREADS=2 MIN_IPS=""
WORK="${WORKDIR:-/work}" STRICT=0 DRY=0

usage() { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
while [ $# -gt 0 ]; do
  case "$1" in
    --input) INPUT="$2"; shift 2;;
    --output) OUTPUT="$2"; shift 2;;
    --samplesheet) SAMPLESHEET_NAME="$2"; shift 2;;
    --fasta) FASTA="$2"; shift 2;;
    --index) INDEX="$2"; shift 2;;
    --index-archive) INDEX_ARCHIVE="$2"; shift 2;;
    --gtf) GTF="$2"; shift 2;;
    --motifs) MOTIFS="$2"; shift 2;;
    --genome-size) GENOME_SIZE="$2"; shift 2;;
    --threads) THREADS="$2"; shift 2;;
    --min-ips)
      if [[ ! "${2:-}" =~ ^[1-6]$ ]]; then
        echo "ERROR: --min-ips requires an integer from 1 to 6" >&2
        exit 1
      fi
      MIN_IPS="$2"; shift 2;;
    --workdir) WORK="$2"; shift 2;;
    --strict) STRICT=1; shift;;
    --dry-run) DRY=1; shift;;
    -h|--help) usage 0;;
    *) echo "ERROR: unknown option $1" >&2; usage 1;;
  esac
done
# AWS Batch parameters cannot be empty, so "none" means "not given".
for v in FASTA INDEX INDEX_ARCHIVE GTF MOTIFS; do [ "${!v}" = "none" ] && printf -v "$v" ''; done
[ -n "$INPUT" ] && [ -n "$OUTPUT" ] || { echo "ERROR: --input and --output are required" >&2; usage 1; }
[ -n "$FASTA$INDEX$INDEX_ARCHIVE" ] || { echo "ERROR: give --fasta, --index or --index-archive" >&2; usage 1; }
if [ "$STRICT" -eq 1 ]; then
  for v in FASTA GTF MOTIFS; do
    [ -n "${!v}" ] || { echo "ERROR: --strict runs every stage, so --$(echo "$v" | tr 'A-Z' 'a-z') is required" >&2; exit 1; }
  done
fi

log()  { printf '\n=== %s ===\n' "$*"; }
run()  { echo "+ $*"; [ "$DRY" -eq 1 ] || "$@"; }
skip() {  # skip <reason>: a stage cannot run; an error under --strict
  echo "WARNING: $1: stage skipped" >&2
  [ "$STRICT" -eq 0 ] || { echo "ERROR: --strict and $1" >&2; exit 1; }
}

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
if [ -n "$MOTIFS" ]; then MOTIFS="$(fetch "$MOTIFS" "$WORK/ref")"; fi

# The genome goes to $WORK/ref/genome.fa, uncompressed and indexed with samtools faidx:
# bedtools getfasta cannot read .gz, and the input folder may be read-only.
GENOME=""
if [ -n "$FASTA" ]; then
  log "Preparing genome sequence"
  src="$(fetch "$FASTA" "$WORK/ref")"
  GENOME="$WORK/ref/genome.fa"
  mkdir -p "$WORK/ref"
  case "$src" in
    *.gz) echo "+ gunzip -c $src > $GENOME"; [ "$DRY" -eq 1 ] || gunzip -c "$src" > "$GENOME";;
    *)    echo "+ cp $src $GENOME";          [ "$DRY" -eq 1 ] || cp "$src" "$GENOME";;
  esac
  run samtools faidx "$GENOME"
fi

if [ -n "$INDEX_ARCHIVE" ]; then
  log "Fetching bowtie2 index"
  ARCH="$(fetch "$INDEX_ARCHIVE" "$WORK/index")"
  run unzip -q -o "$ARCH" -d "$WORK/index"
  if [ "$DRY" -eq 1 ]; then INDEX="$WORK/index/PREFIX"
  else
    case "$INDEX_ARCHIVE" in s3://*) rm -f "$ARCH";; esac   # free the disk space of a downloaded zip
    INDEX="$(bash "$BIN/index_prefix.sh" "$WORK/index")" \
      || { echo "ERROR: no usable bowtie2 index in $INDEX_ARCHIVE" >&2; exit 1; }
    echo "bowtie2 index prefix: $INDEX"
  fi
elif [ -z "$INDEX" ]; then
  log "Building bowtie2 index from $FASTA"
  mkdir -p "$WORK/index"
  echo "+ bowtie2-build --threads $THREADS $GENOME $WORK/index/ref"
  [ "$DRY" -eq 1 ] || bowtie2-build --threads "$THREADS" "$GENOME" "$WORK/index/ref" > "$WORK/index/bowtie2-build.log"
  INDEX="$WORK/index/ref"
fi

# ---------- the stages ----------
log "Samplesheet check (SCRUM3-8)"
run python "$BIN/validate_samplesheet.py" "$SHEET"

log "FastQC + fastp (SCRUM3-8)"
run python "$BIN/preprocess.py" "$SHEET" "$OUT/preprocessing" --threads "$THREADS"

log "bowtie2 alignment (SCRUM3-9)"
run python "$BIN/align.py" "$SHEET" "$OUT/preprocessing/trimmed" "$INDEX" "$OUT/alignment" --threads "$THREADS"

log "samtools sort / markdup / filter (SCRUM3-9)"
run python "$BIN/filter_alignments.py" "$SHEET" "$OUT/alignment/sam" "$OUT/filtered" --threads "$THREADS" --cleanup-sam

log "deepTools coverage tracks, CPM (SCRUM3-20)"
run python "$BIN/coverage_tracks.py" "$OUT/filtered/bam" "$OUT/coverage"

log "MACS3 peaks per IP, q < 0.01 (SCRUM3-12)"
run python "$BIN/call_peaks.py" "$SHEET" "$OUT/filtered/bam" "$OUT/peaks" --genome-size "$GENOME_SIZE"

log "Consensus peaks + featureCounts (SCRUM3-13)"
consensus_cmd=(python "$BIN/consensus_counts.py"
  --samplesheet "$SHEET"
  --peaks-dir "$OUT/peaks"
  --bam-dir "$OUT/filtered/bam"
  --outdir "$OUT/consensus"
  --threads "$THREADS")

# Use the consensus module's default when omitted.
if [ -n "$MIN_IPS" ]; then
  consensus_cmd+=(--min-ips "$MIN_IPS")
fi

run "${consensus_cmd[@]}"

log "PyDESeq2, library-size scaling (SCRUM3-14)"
run python "$BIN/differential_binding.py" --counts "$OUT/consensus/counts.tsv" --samplesheet "$SHEET" --library-sizes "$OUT/consensus/library_sizes.tsv" --outdir "$OUT/stats"

# Runs after PyDESeq2 so it can also write an annotated copy of de_results.tsv.
log "Nearest gene by GENCODE TSS (SCRUM3-18)"
if [ -n "$GTF" ]; then
  run python "$BIN/nearest_gene.py" --peaks "$OUT/consensus/consensus_peaks.bed" --gtf "$GTF" --de-results "$OUT/stats/de_results.tsv" --outdir "$OUT/annotation"
else
  skip "no --gtf given for the nearest-gene stage"
fi

log "Gained sites near the named genes (SCRUM3-49)"
if [ -n "$GTF" ]; then
  run python "$BIN/named_genes.py" --de-results "$OUT/stats/de_results.tsv" --gtf "$GTF" --outdir "$OUT/annotation"
else
  skip "no --gtf given for the named-genes stage"
fi

log "PCA of the IPs + statistics table checks (SCRUM3-17)"
run python "$BIN/pca_ips.py" --counts "$OUT/consensus/counts.tsv" --size-factors "$OUT/stats/size_factors.tsv" --outdir "$OUT/stats"
run python "$BIN/validate_stat_tables.py" --results-dir "$OUT/stats" --counts "$OUT/consensus/counts.tsv" --schema "$SCHEMA"

log "Average signal around gained peaks (SCRUM3-21)"
run python "$BIN/average_signal.py" --de-results "$OUT/stats/de_results.tsv" --bigwig-dir "$OUT/coverage" --outdir "$OUT/signal"

log "Pooled 15-min peaks + top-500 summit sequences (SCRUM3-23)"
if [ -n "$GENOME" ]; then
  run python "$BIN/pooled_peak_calling.py" "$SHEET" "$OUT/filtered/bam" "$GENOME" "$OUT/pooled" --genome-size "$GENOME_SIZE"
else
  skip "no --fasta given for pooled peak calling"
fi

log "MEME SEA motif enrichment (SCRUM3-24)"
if [ -z "$MOTIFS" ]; then
  skip "no --motifs given for SEA"
elif [ -z "$GENOME" ]; then
  skip "no summit sequences, because pooled peak calling did not run"
elif [ "$DRY" -eq 0 ] && [ ! -s "$OUT/pooled/top_peaks_sequences.fa" ]; then
  # Zero pooled peaks is a valid result, not a missing stage: write the same empty table
  # that sea_motif_enrichment.py writes when no motif passes, so every run has motifs.tsv.
  echo "WARNING: the pooled 15-min peaks gave no summit sequences: no motifs to test" >&2
  mkdir -p "$OUT/motifs"
  printf 'rank\tmotif_id\tmotif_alt_id\tconsensus\tlog_evalue\n' > "$OUT/motifs/motifs.tsv"
else
  run python "$BIN/sea_motif_enrichment.py" "$OUT/pooled/top_peaks_sequences.fa" "$MOTIFS" "$OUT/motifs"
fi

log "QC summary + MultiQC (SCRUM3-25)"
if [ -f "$BIN/qc_summary.py" ]; then
  run python "$BIN/qc_summary.py" "$OUT/filtered/alignment_stats.tsv" "$OUT/peaks/peak_counts.tsv" "$OUT" "$OUT/multiqc"
else
  # qc_summary.py (SCRUM3-25) is not merged yet: run MultiQC on the logs directly.
  run multiqc "$OUT" -o "$OUT/multiqc" --force
fi
