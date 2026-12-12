# DeepTune documentation

Index of the documentation set. `README.md` at the repository root is the entry point; this
directory holds the design specifications and the phase records.

Code and tests are the executable truth. Where a specification disagrees with the code, the code
wins and the disagreement is listed under [Design specifications vs the shipped
system](#design-specifications-vs-the-shipped-system) rather than quietly left in place.

## Phase records

Written as each phase was verified, each ending with a reviewer checklist and a verification log.

| Record | Scope | What it proves |
|---|---|---|
| [`phase-1-ui-skeleton.md`](phase-1-ui-skeleton.md) | `apps/web/` | 3-pane console, design tokens, React Flow DAG, time-travel slider |
| [`phase-2-backend-api.md`](phase-2-backend-api.md) | `apps/api/`, `infra/` | strict contracts, sqlglot guard, EXPLAIN sandbox, hypopg shadow DB |
| [`phase-3-ml-engine.md`](phase-3-ml-engine.md) | `packages/ml-engine/` | EXPLAIN→PyG parser, GATv2 cost model, pruning, beam search |
| [`phase-4-integration.md`](phase-4-integration.md) | web + API + engine | live DAG, WebSocket progress + copilot streaming, ONNX inference, the DAG morph (§6.1) |
| [`patch-4-report.md`](patch-4-report.md) | cross-cutting | Duan smearing fix, hypopg validation, production weights, documented conflicts |
| [`grouped-split-repair.md`](grouped-split-repair.md) | `packages/ml-engine/` | shape-level `template_id`, grouped validation split, honest retrain numbers, residual train/test shape overlap |

## Design specifications (`blueprints/`)

These are the working specifications, converted to Markdown and kept for provenance. They were
written **before** the implementation existed, so they describe intent, not the shipped system.
Each file carries a header saying whether it shipped as written or was superseded in part.

| File | Holds | Status |
|---|---|---|
| [`PATCHFILE_FINAL_DEMO.md`](blueprints/PATCHFILE_FINAL_DEMO.md) | demo bootstrap, demo-mode auth fallback | shipped |
| [`PATCHFILE_MEASUREMENT.md`](blueprints/PATCHFILE_MEASUREMENT.md) | the **UI** spec (U0–U6) — see naming note | partly superseded |
| [`PATCHFILE_MODELLING.md`](blueprints/PATCHFILE_MODELLING.md) | the **measurement** spec (M1–M5) — see naming note | shipped |
| [`PATCHFILE_OPS.md`](blueprints/PATCHFILE_OPS.md) | CI, Alembic, socket ownership, stream tickets, generated metrics | shipped |
| [`PATCHFILE_GOLDEN_BASIS.md`](blueprints/PATCHFILE_GOLDEN_BASIS.md) | provenance labels on the golden-path payload and the closed-form recommender | shipped |
| [`PATCHFILE_UNBLOCK.md`](blueprints/PATCHFILE_UNBLOCK.md) | landing the local commits on `origin/main`, proving remote state and CI, scope labels | operational |
| [`PATCHFILE_2.0.md`](blueprints/PATCHFILE_2.0.md) | null-contract, VACUUM, neuro-symbolic loop, GNN over-smoothing | shipped |
| [`PATCHFILE_3.0.md`](blueprints/PATCHFILE_3.0.md) | socket zombies, Redis→in-memory, tmpfs, benchmarking prose, polling | shipped |
| [`GROUPED_SPLIT_LEAKAGE_REPAIR.md`](blueprints/GROUPED_SPLIT_LEAKAGE_REPAIR.md) | shape-level provenance, split-integrity tests, honest retrain | shipped; ρ prediction superseded |

### Naming note

The filenames drifted from their contents during drafting, and this is preserved rather than
papered over:

- `PATCHFILE_MEASUREMENT.md` contains the **UI** specification.
- `PATCHFILE_MODELLING.md` contains the **measurement** specification.
- A fourth draft named `PATCHFILE_UI.md` was byte-identical to `PATCHFILE_OPS.md`; it is not
  published so the OPS spec exists once.

The binary source documents (`.docx` / `.pdf` / `.xlsx` / `.html`) are git-ignored and not
published. Phase records cite those originals by name; that is a reference to local working
material, not a broken link in this repository. The reviewer/enforcer constitution is agent
scaffolding rather than documentation, and the project constitution that mirrors it is kept local
and git-ignored; neither is published.

## Design specifications vs the shipped system

These are the drifts that matter to a reader comparing a specification with the code. Every row
was checked against the repository, not assumed.

| Area | Specification (v1) | Shipped |
|---|---|---|
| GNN depth | 3-layer GATv2 | **2 layers + `skip_proj` residual** (`MODEL_LAYERS`, `models/gatv2.py`) |
| Caching | Redis via `fastapi-cache2` | **in-process `cachetools` TTL cache**, no external service (`core/cache.py`) |
| Client data layer | TanStack Query | **Zustand stores** + a typed `fetch` wrapper |
| Shadow storage | `tmpfs` volume | **disk-backed named volume** (`shadow_data`); `tmpfs` removed to stop host OOM |
| Training corpus | 50,000 labelled plans | **5,000 synthetic plans** (1,500 / 1,700 / 1,800 per tier, plus validation and test) |
| Benchmarks | TPC-H, TPC-DS, IMDB | **synthetic TPC-H-like workload only**; real collection needs a live PostgreSQL instance |
| Metadata schema | six tables incl. `users` and `password_hash` | **two tables** (`target_databases`, `analysis_runs`); Alembic `0001` → `0002` |
| Explainability | SHAP attribution | **GATv2 attention weights** surfaced as `NodeAttention` records; SHAP is not implemented |
| Query rewrite | LLM rewrites the SQL | **not implemented**; recommendations only, and the Rewrite chip was removed |
| Connect flow | "Connect Database" modal + pasted JWT | **demo mode falls back silently** to the golden path; no modal, no JWT prompt |

## Measurement protocol

Every latency value in this repository — baseline, optimized, and hypopg-validated — uses the
**median-of-5 runs protocol**:

> Execute `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` five times, discard the fastest and slowest
> samples, and report the median of the remaining three samples.

`EXPLAIN_MEASUREMENT_RUNS` (default `5`) controls the sample count and
`apps/api/src/services/explain.py::explain_steady_state()` implements the trim. There is no
"warm-up run", no "average of the next two", and no single-shot latency anywhere in the codebase.

Model quality is reported as MAE, RMSE and Spearman ρ — never as "accuracy", which is not a
meaningful metric for a cost regressor. The current numbers live in
[`artifacts/metrics.json`](../artifacts/metrics.json) and are rendered into the root README by
`scripts/render_metrics.py`; `--check` fails if the two disagree.

## Conventions

- Phase records are written as they are verified, not afterwards.
- Code and tests are the executable truth. A record that disagrees with a test is a bug in the
  record.
- Never commit `.env` files, credentials, or model weights (`*.pt`, `*.onnx`,
  `packages/ml-engine/weights/` are git-ignored).
- Blueprints are Markdown only; `docs-consistency` in CI fails if a `.docx` / `.pdf` / `.xlsx` /
  `.html` file is ever tracked again.
