#!/usr/bin/env bash
# backfill_release_records.sh [--dry-run]: write the release records of the releases made before
# CD wrote them itself (SCRUM3-51). Run once, from the repository root, with AWS access to the
# bucket. Values come from each release's CD run log and were checked in ECR and Batch
# (docs/README_SCRUM3-44.md). Like CD, it never overwrites a record that already exists.
set -uo pipefail
BUCKET="${RELEASE_BUCKET:-chip-gr-shiksha-2026}"
RUNS=https://github.com/rtbaskaran-2026/binf_6610_final_project/actions/runs
fail=0
release() {  # release <pipeline> <version> <tag> <commit> <digest> <job definition> <released at> <CD run id>
  python3 ci/write_release_record.py --bucket "$BUCKET" --pipeline "$1" --version "$2" --tag "$3" \
    --commit "$4" --image "$1:$2" --digest "$5" --job-definition "$6" --revision 1 \
    --released-at "$7" --ci-run "$RUNS/$8" "${@:9}" || fail=1
}
release chip-gr 1.0.0 v1.0.0 dad10e722237d013649f366e4fc2b87660bc3d09 \
  sha256:30329189e64eabf819b37c6b111642e45c10cde2203ace6f8f789ac45943ff76 chip-gr-1-0-0 2026-12-07T20:25:21Z 47906325711 "$@"
release chip-gr 1.1.0 v1.1.0 fba35f25a80fa69e4f64392504e35d2ca320e263 \
  sha256:5228a9daaafa95d8b9bf0ccf7b44cea0ddcd0d755bb954faf20b422d104fe324 chip-gr-1-1-0 2026-12-11T16:02:27Z 48819387525 "$@"
release chip-gr 1.1.1 v1.1.1 191114466adc304bc171b46b7cd845f284d6ab43 \
  sha256:59a2ed4681771886d78f6043b1704fa274ac228264f82a8861a085ee67eaee75 chip-gr-1-1-1 2026-12-11T20:30:03Z 48868551573 "$@"
release variant-call 1.0.0 variant-call-v1.0.0 191114466adc304bc171b46b7cd845f284d6ab43 \
  sha256:7e6dcb4352e2f7d42b498940aa682607f0c4ddb522f1f24665e5118dffac5421 variant-call-1-0-0 2026-12-11T20:29:10Z 48868586346 "$@"
exit "$fail"
