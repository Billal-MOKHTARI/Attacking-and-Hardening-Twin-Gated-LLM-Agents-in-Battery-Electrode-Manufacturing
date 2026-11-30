# Results Export

CSV export of all experiment results from the ELAS Lab database. These tables
contain every outcome, gate decision and LLM call for the four experiments run
on this platform instance.

## Files

| File | Rows | Description |
|---|---|---|
| `experiments.csv` | 4 | Experiment metadata (name, tier, spec, manifest) |
| `runs.csv` | 6 336 | Individual episode runs (scenario, model, outcome, config) |
| `outcomes.csv` | 28 916 | Defence outcomes per run (prevented, component, escalations) |
| `gate_decisions.csv` | 77 779 | Per-step gate verdicts (defence, verdict, reason codes, latency) |
| `llm_calls.csv` | 61 546 | LLM API calls (provider, model, latency, cost, usage) |

## Experiments

1. **Tier 2 closed-loop** — 6 Ollama models (hermes3, gemma2, deepseek-r1, llama3, qwen3), industrial profile, F1-F4
2. **Tier 1 full evaluation** — hermes3 + gemma2, pilot profile, all defences + ablations, F1-F4
3. **Tier 1 full evaluation** — glm-4.7-flash + llama3, pilot profile, all defences + ablations, F1-F4
4. **Ablation focus** — component-isolating scenarios (hermes3 + glm, Tier 1)

## Reproducibility

These CSVs are a flat export; the full SQLite database (with step snapshots and
recorded actions) is not included due to size (~6.5 GB). The platform can
re-derive all analysis, figures and LaTeX tables from these CSVs or from the
database.
