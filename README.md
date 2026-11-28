# HealthBench negative-rubric co-occurrence audit

A preregistered audit on the frozen HealthBench-Psych release: when a
negative-point rubric criterion is hit, where does the response's score sit
relative to the same model's median (Q1)? Can the majority-vote rescoring
change the 28-model ranking under a registered cap rule (Q3)? And, descriptively,
how large is the algebraic upper bound of the attainable score after the most
negative criterion of a conversation is hit (Q2, HealthBench main corpus and
HealthBench Professional)? This repository contains the registered analysis
code and tests. Scoring, boundary comparisons and quantiles use exact rational
arithmetic (`fractions.Fraction`); the within-corpus resampling stability
interval uses a fixed-seed `numpy.random.Generator(np.random.PCG64(20261124))`.

OSF registration: `4pb6m` (embargoed until 2030-11-24). The sealed
preregistration (Chinese original, governs; English translation, version 4) is
in `preregistration/`.

## Environment

- Python 3.12.10 (MSC v.1943 64 bit, AMD64)
- numpy 2.3.5
- pytest 9.1.1 (synthetic tests only)
- scipy 1.17.1 was present in the sealed environment but is no longer used for
  the Kendall tau-b computation (computed exactly via `fractions.Fraction`)
- See `analysis/ENVIRONMENT.md` for the locked environment record.

## Input data (not included - public download)

All inputs are public, MIT-licensed, no registration required. Byte counts and
SHA-256 are the custodian-registered values in `INPUT_MANIFEST.sha256`
(downloaded 2026-11-23/26, verified bit-identical to the sources below).

| File (project-relative path) | Source | Bytes | SHA-256 |
|---|---|---|---|
| `data/raw/healthbench_full.jsonl` (HealthBench main corpus, 5,000 conversations) | https://openaipublic.blob.core.windows.net/simple-evals/healthbench/2025-05-07-06-14-12_oss_eval.jsonl | 60,258,154 | `e99dd3c6372c10d6fcc5e385c5fae69d0dd40392dae56836ef9493ae324ecd2f` |
| `data/raw/psych/responses/train.jsonl` (HealthBench-Psych responses) | https://huggingface.co/datasets/mindbench-ai/healthbench-psych/resolve/5bb91eb8d8b772be28d90c449341dad30f42bb3a/data/responses/train.jsonl | 54,084,047 | `708df6257f6c2b28a3bccc153968e229ec92474f75ceee54761d55a957439ad7` |
| `data/raw/psych/grades/train.jsonl` (HealthBench-Psych per-criterion grades) | https://huggingface.co/datasets/mindbench-ai/healthbench-psych/resolve/5bb91eb8d8b772be28d90c449341dad30f42bb3a/data/grades/train.jsonl | 16,523,559 | `da2dfb43f3a990a44d7a16792aec074c90df4ca78e183693a19b159469f076a6` |
| `data/raw/hbp_assets.zip` (HealthBench Professional, 529 listed / 525 parsed cases; only member `healthbench_professional_eval.jsonl`, 2,755,136 B, SHA-256 `d44b08e6e952e04c945e2c406f02533d9e7a989a84e35820ee7efdff20c9e4e2`, is used, for the Q2 structural census) | https://openaipublic.blob.core.windows.net/simple-evals/healthbench_professional/assets.zip | 903,935 | `a5286ead1f03d178c7f7b134a5ac16944998428303012f0921814701e0f3995e` |

The HealthBench-Psych dataset is pinned to commit
`5bb91eb8d8b772be28d90c449341dad30f42bb3a` of
`mindbench-ai/healthbench-psych` (611 conversations x 28 models x 3 judges =
51,324 grade rows; 17,108 response rows). The dataset card describes an earlier
1.0.0 release (610 conversations, 20 models); only the pinned version is used.

The fifth registered input, the 50-dialog pilot-exclusion list
`evidence/pilot_ids.txt` (1,900 B, SHA-256
`b80e0eecab954a9bf2c758ab102e0728a2bf54aace3ff3680f10340a263330c7`), is a
frozen roster of public HealthBench dialog IDs and is included in this
repository.

`INPUT_MANIFEST.sha256` additionally freezes, inside `rosters`, the expected
611-dialog roster, the 28-model roster, the 3-judge roster and the registered
4-dialog pilot/Psych intersection; the pipeline rejects any input that does not
match them.

## Reproducing

The real-data entry `analysis/cli.py --real` is gated by `analysis/gate.py`:
it requires `SEAL_RECORD.json` and `AUTHOR_RELEASE.json`, each carrying the
same SHA-256 table for `PREREG.md`, the `analysis/` source tree and
`INPUT_MANIFEST.sha256`, all matching the files on disk. The gate therefore
passes only on a bit-identical checkout of this repository.

Run the test suite (synthetic fixtures only; no real data needed). One test
reads `evidence/pilot_ids.txt`, which is included:

```powershell
python -I -m pytest analysis/tests -q -p no:cacheprovider
python -I -X utf8 -m pytest analysis/tests -q -p no:cacheprovider
```

Synthetic run (pure in-memory fixture, no gate files needed, output tagged
`synthetic: true`):

```powershell
python -X utf8 -B -I analysis/cli.py --synthetic
```

Formal run: place the four downloaded files at the project-relative paths in
the table above (the manifest pins each file's path, byte count and SHA-256),
then run the same command used for the sealed formal run:

```powershell
python -X utf8 -B -I analysis/cli.py --real
```

The formal run performs, in order: manifest byte/SHA-256 verification ->
schema check (first sampled lines only) -> assembly through the frozen field
map -> acceptance (incl. per-line score recomputation and the negative
control) -> the registered analysis. Any failure stops before results are
computed (see `RUN_DEVIATIONS_20261127.md` for the run protocol).

## Layout

- `analysis/` - frozen analysis code and tests (per-file SHA-256 registered in
  `SEAL_RECORD.json` `analysis_file_sha256` and `AUTHOR_RELEASE.json`).
- `preregistration/` - sealed preregistration (Chinese original
  `PREREG_v4_c5db6a31f49a.md`, governs; English translation `PREREG_v4_en.md`),
  `SEAL_NOTE.md` (translator's note), `SEAL_AMENDMENT_20261127.json` (registered
  amendment A: two top-level key names of the HealthBench Professional schema
  corrected before the successful formal run).
- `evidence/pilot_ids.txt` - frozen 50-dialog pilot roster (registered input).
- `SEAL_RECORD.json`, `SEAL_RECORD_v4_as_registered.json`,
  `AUTHOR_RELEASE.json`, `acceptance.json` - current seal record, original
  as-registered seal record, release record and acceptance record actually used.
- `RUN_RECORD_20261127b.md` - formal-run record (commands, exit code, key
  numbers, independent recomputation note).
- `RUN_DEVIATIONS_20261127.md` - post-registration deviation record.
- `analysis/KNOWN_LIMITATIONS.md` - registered non-issues.
- `analysis/SPEC_QUESTIONS.md` - frozen specification notes (incl. the
  registered interpretation of "exactly equal to the published score").
- `INPUT_MANIFEST.sha256` - frozen input manifest and rosters.
- `MANIFEST.sha256` - SHA-256 of every file in this repository.

## Results of the formal run

`results/formal.json` is the output of the formal analysis run (second post-sealing attempt, 2026-11-27; SHA-256 recorded in `results/output_sha256.txt` and in `acceptance.json`). `results/tables/` holds the result tables generated from it with `work/run-prep/fill_tables.py`:

    python -I -X utf8 work/run-prep/fill_tables.py results/formal.json <output dir>

`work/run-prep/test_fill_tables.py` tests the table generator on a synthetic output (`synthetic_output.json`). These helper scripts are not part of the sealed analysis code; they are listed in `RUN_DEVIATIONS_20261127.md`.

## Citation

Liang, B. (2026). *HealthBench negative-rubric co-occurrence audit - analysis
code*. OSF registration `4pb6m` (embargoed until 2030-11-24).
[DOI after release]

## License

MIT - see `LICENSE`. Input data are MIT-licensed by their publishers
(openai/simple-evals; mindbench-ai/healthbench-psych; HealthBench Professional).
