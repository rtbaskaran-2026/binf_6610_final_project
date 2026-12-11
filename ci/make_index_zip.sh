#!/usr/bin/env bash
# make_index_zip.sh <reference.fa[.gz]> <out.zip>: a bowtie2 index zip like the public GRCh38 one,
# for testing --index-archive in CI. The .rev files go first, so a lookup that picks the first
# *.1.bt2 it finds would get the wrong prefix (smoke_index.rev), as on Batch on 11 December.
set -euo pipefail
fasta="$1" out="$2"
tmp="$(mktemp -d)"
case "$fasta" in *.gz) gunzip -c "$fasta" > "$tmp/ref.fa";; *) cp "$fasta" "$tmp/ref.fa";; esac
bowtie2-build -q "$tmp/ref.fa" "$tmp/smoke_index"
python - "$tmp" "$out" <<'PY'
import glob, os, sys, zipfile
tmp, out = sys.argv[1], sys.argv[2]
files = sorted(glob.glob(os.path.join(tmp, "smoke_index.*")), key=lambda f: ".rev." not in f)
with zipfile.ZipFile(out, "w") as z:
    for f in files:
        z.write(f, os.path.basename(f))
print("index zip:", [os.path.basename(f) for f in files])
PY
rm -rf "$tmp"
