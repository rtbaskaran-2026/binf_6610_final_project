#!/usr/bin/env bash
# Checks that every tool in the image has the version the research request names,
# and that the pipeline's Python modules start (SCRUM3-26).
set -uo pipefail
fail=0

check() {  # check <label> <expected text> <command...>
  local label="$1" expected="$2"; shift 2
  local out
  out=$("$@" 2>&1 | head -n 5)
  if grep -qF -- "$expected" <<<"$out"; then
    printf 'OK    %-12s %s\n' "$label" "$expected"
  else
    printf 'FAIL  %-12s expected "%s", got: %s\n' "$label" "$expected" "$(head -n1 <<<"$out")"
    fail=1
  fi
}

check FastQC    "0.13.0" fastqc --version
check fastp     "1.4.0"  fastp --version
check bowtie2   "2.5.5"  bowtie2 --version
check samtools  "1.23"   samtools --version        # 1.23 or a 1.23.x patch release
check deepTools "3.5.6"  bamCoverage --version
check MACS3     "3.1.0"  macs3 --version
check Subread   "2.1.1"  featureCounts -v
check bedtools  "2.31.1" bedtools --version
check MEME      "5.5.9"  sea --version
check MultiQC   "1.35"   multiqc --version
check Python    "3.12"   python --version
check pandas    "3.1.0"  python -c "import pandas; print(pandas.__version__)"
check PyDESeq2  "0.5.4"  python -c "import pydeseq2; print(pydeseq2.__version__)"
check awscli    "aws-cli" aws --version

# Every pipeline script must at least start and print its usage.
for s in /app/bin/validate_samplesheet.py /app/bin/preprocess.py /app/bin/align.py \
         /app/bin/filter_alignments.py /app/bin/call_peaks.py /app/bin/consensus_counts.py \
         /app/bin/differential_binding.py /app/bin/pca_ips.py /app/bin/validate_stat_tables.py; do
  if python "$s" --help >/dev/null 2>&1; then
    echo "OK    module       $(basename "$s")"
  else
    echo "FAIL  module       $(basename "$s") did not start"; fail=1
  fi
done

[ "$fail" -eq 0 ] && echo "All checks passed." || echo "Some checks FAILED."
exit "$fail"
