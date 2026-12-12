# DeepTune ML Engine (Phase 3)

Pure PyTorch/PyG core for the neuro-symbolic optimizer. No web framework, no
database driver, no training logic in `apps/api`.

```
packages/ml-engine/
├── src/
│   ├── parsers/      # EXPLAIN JSON -> PyG Data
│   ├── models/       # 3-layer GATv2 + global attention pooling
│   ├── search/       # symbolic pruning + GNN-guided beam search
│   ├── training/     # synthetic workload, curriculum training, metrics
│   ├── config.py     # feature vocabularies and engine limits
│   └── inference.py  # PlanOptimizer facade (loaded once by the API in Phase 4)
├── tests/
├── weights/          # git-ignored .pt checkpoints
├── requirements.txt
└── setup.py
```

## Setup

```bash
cd packages/ml-engine
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # POSIX: .venv/bin/python
.venv/Scripts/python -m pytest                                # 70 tests
```

## Train the demo checkpoint

```bash
cd packages/ml-engine
PYTHONPATH=src .venv/Scripts/python -m training.train \
  --epochs 120 --train-per-tier 1500 1700 1800 --val-size 150 --test-size 200 \
  --out weights/demo-final.pt
PYTHONPATH=src .venv/Scripts/python -m training.evaluate \
  --checkpoint weights/demo-final.pt --tier 3
```

`make ml-train-full` runs the same recipe. `PYTHONPATH=src` is only needed for
the module CLIs; installing with `pip install -e .` also works. Weights are
never committed.

Samples carry a `template_id` derived from the plan shape (`shape_group_id`), and
validation is carved out with a grouped split, so a plan shape cannot appear on
both sides of the train/validation boundary. The shipped checkpoint scores
ρ = 0.9684 with MAE = 93.12 ms on a fresh 200-sample tier-3 draw
(`training.evaluate --tier 3 --seed 999`), and ρ = 0.9726 with MAE = 92.09 ms
and median Q-error 1.0701 on the mixed-tier test split. Duan's smearing factor
is calibrated on the grouped validation split (`S = 0.9757`, the value stored in
the checkpoint and applied at inference); measured on the test split it is
`1.023`. See
[`../../docs/grouped-split-repair.md`](../../docs/grouped-split-repair.md) for the
before/after comparison and the residual shape overlap between train and test.

## Inference

```python
from inference import InferenceConfig, PlanOptimizer

optimizer = PlanOptimizer(InferenceConfig(checkpoint_path="weights/demo-final.pt"))
report = optimizer.optimize(sql=sql, plan=explain_json, catalog=catalog)
```

The facade loads the model once, builds the base QEP graph, runs symbolic
pruning, scores candidate configurations with `torch.no_grad()`, and returns
reviewable `CREATE INDEX CONCURRENTLY` scripts. Phase 4 passes hypopg-modified
plans through `candidate_plan_builder`; Phase 3 ships a deterministic
`HeuristicPlanBuilder` for standalone use.

## Metrics

Regression is evaluated with MAE, RMSE, Spearman rank correlation, median
Q-error, and MAPE. "Accuracy" is never used for the cost model.
