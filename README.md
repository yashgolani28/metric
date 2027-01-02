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

### Automated regression gate
Send a paired comparison payload to `POST /gate` to enforce minimum shared coverage, maximum tolerated F1 and latency-budget compliance drops, and optionally citation recall drop. The response has a boolean `passed` and individual check results, suitable for CI clients. Missing paired samples or undefined required metrics cannot pass. The HTTP response remains 200 for a completed evaluation, so clients must inspect the boolean.

Run release regression checks directly in CI with `python gate_cli.py fixture.json` (same JSON schema as `POST /gate`). It prints the gate report as JSON and exits 0 for pass, 1 for policy failure, or 2 for invalid input. No service or external API is needed.

Evaluation results include per-candidate sample count, nearest-rank p50/p95 and maximum latency in milliseconds, derived from supplied observations. Non-finite latency values are rejected; these are observed fixture statistics, not an inference benchmark.

`POST /evaluate/rubric` aggregates supplied human or model-judge ratings using named criteria with positive weights, explicit case IDs, and scores between 0 and 1. Returns per-criterion means, weighted overall score, case results, coverage, and judge label. Missing criteria, duplicates, and invalid values are rejected. Metric does not invoke or validate the judge itself.

Supply observed `cost_usd` per response and an optional `max_mean_cost_increase_usd` gate threshold. The gate compares mean matched-case USD cost increases and fails closed when a paired cost is missing. These are caller-supplied observations, not estimates or API charges.

`POST /compare/rubric` compares two candidates using the same supplied judge criteria and matched case IDs only. It reports weighted and criterion-level deltas, regression IDs, paired coverage and unmatched cases, avoiding misleading comparisons of unequal evaluated sets.

`POST /evaluate/judge-agreement` accepts the rubric evaluation body plus `second_judge` and `second_ratings`. It compares only shared candidate/case ratings, reports unmatched counts and per-criterion and weighted absolute difference/exact agreement. No judge is called remotely.
