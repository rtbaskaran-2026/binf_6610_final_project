# BINF6610 Final Project - Group 3

Scientific Computing (BINF6610), Final Project.

## What this project is
A small computing platform for a research group studying the glucocorticoid receptor (GR). It runs two pipelines on AWS Batch from a web page:

- **chip-gr** (new): a ChIP-seq pipeline that finds where GR binds the genome 15 minutes after dexamethasone compared with no hormone, which genes lie near the sites that gain GR, and which DNA motif marks the strongest sites.
- **variant-call**: the variant-calling pipeline from the course assignments.

A scientist chooses a pipeline and data on the New run form, starts a run on AWS Batch, and reads the answers on a results page.

## Repository layout
- `bin/`: pipeline scripts
- `docs/`: one README per task (e.g. README_SCRUM3-14.md)
- `schemas/`: expected columns of the output tables
- `tests/`: automated tests

## Team
- Dianah Kasemire
- Asmitha Nagajothi Purushotam
- Fardina Tabassum
- Mollina Kaul
- Shiksha Nayak
- Aarthee Baskaran
