# Finance CPT release integration

Release: [finance-corpus-cpt-v1](https://github.com/lomooc-kk/Large-Model-Automatic-Verification-Tool-for-Listed-Firms-Research-Reports-via-Structural-Opt./releases/tag/finance-corpus-cpt-v1).

The release tag points to commit `15312b3`; the training toolkit is supplied by
`origin/feat/finance-zh-cpt-kit` at `d822563`. Only its additive
`corpora/finance_zh_cpt_kit` directory is imported on top of main `a3a3775`.
Existing Pi/OpenViking code and local deployment fixes are retained.

## Install and validate on Windows

From the repository root:

```powershell
& .\.venv-openviking\Scripts\python.exe tools\install_finance_cpt_release.py
& .\.venv-openviking\Scripts\python.exe corpora\finance_zh_cpt_kit\scripts\verify_corpus.py
& .\.venv-openviking\Scripts\python.exe corpora\finance_zh_cpt_kit\train\selftest.py --full
```

The installer downloads 1,200,466,158 bytes, resumes fixed-size parts, checks
the release SHA256, then extracts only the two data files to the toolkit's
expected `data/` directory. Both gzip files must match `MANIFEST.json`.
The download cache and corpus data are Git-ignored. The local install receipt
is `corpora/finance_zh_cpt_kit/data/installation.json`.

The catalog entry `peopletech-financial-cpt-v1` provides the training and
validation paths. Expected counts: 665,605 training records, 35,153 validation
records, 700,758 total. Publisher and year classifications are preserved in
each record (`source`, `date`, `year`) and summarized in `stats.json`.

## Usage boundaries

This is continued-pretraining input. Installation does not train or change the
model used by the checker. The upstream training entrypoint is `run_cpt.sh`;
follow `QUICKSTART.md` and `TRAINING_GUIDE.md` in a suitable training environment.
No training dependencies or base model downloads are needed to validate data.

OpenViking continues to use explicitly exported evidence libraries. This corpus
is not automatically treated as verified company disclosure. Its train/val
split remains intact; any retrieval experiment should use an isolated `eval-*`
namespace and never mix held-out validation records into training evidence.

The existing `yjparse.corpus.import_jsonl` reader accepts these `.jsonl.gz` files.
Use a bounded training-file sample when validating an optional retrieval export;
full-corpus indexing needs its own capacity and long-document coverage checks.
