PRAGMA foreign_keys = ON;

INSERT INTO pipelines (name, version, implementation)
VALUES
    ('variant-call', '1.0.0', 'nextflow'),
    ('variant-call', '1.0.0', 'snakemake'),
    ('chip-gr', '1.0.0', 'bash'),
    ('chip-gr', '1.1.0', 'bash'),
    ('chip-gr', '1.1.1', 'bash')
ON CONFLICT (name, version, implementation) DO NOTHING;

-- chip-gr 1.1.0 adds the consensus threshold (the 4 December change); 1.1.1 (the bowtie2
-- index fix) keeps it. The default of 2 gives the same peaks as 1.0.0. Keep the accepted
-- values the same as MIN_IPS_ALLOWED in web/pipelines.py (the New run form).
-- Re-running this file updates an existing database.
INSERT INTO pipeline_settings (pipeline_id, name, label, default_value, allowed_values, description)
SELECT pipeline_id, 'min_ips', 'Minimum IPs per peak', '2', '1,2,3',
       'Keep a consensus peak only when at least this many of the 6 IPs called it'
FROM pipelines
WHERE name = 'chip-gr' AND version IN ('1.1.0', '1.1.1') AND implementation = 'bash'
ON CONFLICT (pipeline_id, name) DO UPDATE SET
    label = excluded.label,
    default_value = excluded.default_value,
    allowed_values = excluded.allowed_values,
    description = excluded.description;
