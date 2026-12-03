# chip-gr: one image holding every tool of the 13-stage ChIP-seq pipeline.
FROM mambaorg/micromamba:1.5.8

COPY --chown=$MAMBA_USER:$MAMBA_USER environment.yml /tmp/environment.yml
RUN micromamba install -y -n base -f /tmp/environment.yml \
    && micromamba clean --all --yes

# Scratch space for Batch jobs (inputs, alignments, outputs).
USER root
RUN mkdir -p /work && chmod 777 /work
USER $MAMBA_USER

WORKDIR /app
COPY --chown=$MAMBA_USER:$MAMBA_USER bin/ /app/bin/
COPY --chown=$MAMBA_USER:$MAMBA_USER schemas/ /app/schemas/
COPY --chown=$MAMBA_USER:$MAMBA_USER tests/*.py /app/tests/
COPY --chown=$MAMBA_USER:$MAMBA_USER ci/ /app/ci/

# The micromamba entrypoint activates the environment for any command given.
