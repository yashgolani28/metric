# Metric
**LLM evaluation | MVP v0.1**

Compare candidate responses using exact match, token F1, citation recall and latency budgets.

## Run locally

```bash
python -m venv .venv
# Activate the environment for your OS.
pip install -r requirements.txt
uvicorn app:app --reload
```

Open http://127.0.0.1:8000/docs for an interactive API. Use `POST /evaluate` with the sample request in `example.json`.

```bash
python -m pytest -q
```

## Scope

Reference-based offline evaluation; no model-as-judge or provider integration.

## Next milestones

- Add production-grade identity, observability and secure configuration where applicable.
- Add domain-specific integration and evaluation against representative data.
- Publish a reproducible end-to-end demo and measured results.

Built with Python and FastAPI. All examples use synthetic data.

### Paired regression comparison
Send the evaluation payload to `POST /compare` plus `baseline` and `challenger` candidate names. The API compares only cases both candidates answered, returns challenger-minus-baseline metric deltas and per-metric regression/improvement case IDs, and reports missing coverage separately. Undefined deltas return null rather than zero. This is deterministic reference-based scoring, not model judging.

### Interactive workbench

Open http://127.0.0.1:8000/ to run the evaluation dashboard. Paste a dataset or load the synthetic sample, compare candidate scores and coverage, inspect paired regression deltas, and view the raw API results. Inputs are sent only to the local Metric API; there is no external judge or saved dataset.
