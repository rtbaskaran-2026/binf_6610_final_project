# SCRUM3-26: Container with all ChIP-seq software

## Files
- `environment.yml`: every tool at the version named in the research request
- `Dockerfile`: one image (micromamba base) with the tools, `bin/`, `schemas/`, `tests/` and `ci/`
- `ci/verify_container.sh`: checks each tool's version and that each pipeline script starts

## Build and check
    docker build --platform linux/amd64 -t chip-gr:dev .
    docker run --rm --platform linux/amd64 chip-gr:dev bash /app/ci/verify_container.sh

`--platform linux/amd64` matters on Apple-silicon Macs, because AWS Batch runs x86.

## Notes
- samtools: `samtools=1.23` also accepts the 1.23.x patch release the team used (1.23.1).
- The image contains the awscli, so a Batch job can fetch inputs and upload results.
- Results of the verification run: paste the output of `verify_container.sh` here.
