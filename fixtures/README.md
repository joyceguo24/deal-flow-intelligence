# Golden eval cases

Invented companies only. Each directory is one case; see `backend/app/evals/cases.py` for
the format. `script.yaml` holds hand-written answers for `fake` mode, so CI exercises the
pipeline, the grounding checks and the metrics without network or cost. It does not measure
a model: for that, run `python -m app.evals.cli run --mode live` (costs money; ask first).
