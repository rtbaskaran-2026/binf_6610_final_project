# Smoke dataset: GR ChIP-seq after dexamethasone

For testing that a pipeline runs, on a laptop, in GitHub Actions and on AWS. Its results are not results.

- **Windows:** 17 regions of 100 kb, one on each of 17 chromosomes, listed in `windows.txt` as
  `chromosome:start-end`.
- **Reads:** for all 12 samples, every read that fell inside the windows in an analysis of the full data, turned
  back into FASTQ: 3,664 to 18,942 reads a file, 2.6 MB in `fastq/`. Only reads with a mapping quality of 30 or
  more, duplicates removed, were kept, so a pipeline's own filters will remove few of them.
- **Samplesheet:** `samplesheet.csv`, the same columns as the full one, pointing at `fastq/`.
- **Reference:** `ref/region.fa.gz`, the 17 windows' sequences, each named after its chromosome and numbered from 1;
  `ref/region.gtf.gz`, the full annotation's features that lie inside the windows, their coordinates shifted to
  match (7,155 lines); `ref/motifs.meme`, the same JASPAR file as `../ref/`. Build your smoke reference from them as
  you build the full one from `../ref/`.

**Tailored to the answer.** The windows were chosen from the results of an analysis of the full data. Each is
centred on one of the strongest GR peaks: those next to FKBP5, PER1, DUSP1, ERRFI1, KLF9 and ANGPTL4, genes that
glucocorticoids induce, and on 11 other chromosomes the window holding the most such peaks. So the smoke data hold
strong GR peaks by construction. A smoke run tests that the pipeline runs. Its peaks, its differential calls and its
motifs cover these windows only, and they are not a check on the analysis. A gene that runs past a window's edge
keeps only the features that lie inside the window, and its `gene` line is left out: FKBP5 is one such gene.

**Credits.** The windows' sequences are GRCh38, as distributed by NCBI; the annotation is GENCODE release 50
(https://www.gencodegenes.org). The motifs are JASPAR 2026 (https://jaspar.elixir.no), licensed under CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/).
