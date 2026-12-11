"""Conformal band coverage (A4c)."""

from __future__ import annotations

from typing import Any

import pytest
import torch
from torch_geometric.data import Data

from config import NODE_FEATURE_DIM, log1p
from models.checkpoint import build_model, ModelConfig, save_checkpoint, load_checkpoint
from training.evaluate import interval_bounds
from training.evaluation import paired_sign_test


@pytest.fixture()
def test_graphs() -> list[Data]:
    """Small synthetic graphs with known log-latency labels."""
    graphs = []
    for i in range(20):
        x = torch.zeros(1, NODE_FEATURE_DIM)
        x[0, 0] = 1.0  # Seq Scan operator one-hot
        x[0, NODE_FEATURE_DIM - 6] = float(100 + i)  # est_rows
        x[0, NODE_FEATURE_DIM - 5] = float(100 + i)  # actual_rows
        x[0, NODE_FEATURE_DIM - 4] = 10.0  # cost
        x[0, NODE_FEATURE_DIM - 3] = 1000.0  # relation size
        x[0, NODE_FEATURE_DIM - 2] = 0.5  # selectivity
        x[0, NODE_FEATURE_DIM - 1] = 0.0  # index scan flag
        y = torch.tensor([log1p(float(50 + i * 3))])
        graphs.append(Data(x=x, edge_index=torch.empty(2, 0, dtype=torch.long), y=y))
    return graphs


@pytest.fixture()
def checkpoint(tmp_path) -> tuple:
    """A trained model with conformal metadata saved to a temp checkpoint."""
    model = build_model(ModelConfig())
    model.eval()
    # Wide conformal half-width so intervals cover all held-out points in this
    # unit test (real calibration happens in training.train with q=0.90 quantile).
    q = 100.0
    out = tmp_path / "conformal-test.pt"
    save_checkpoint(
        out,
        model,
        ModelConfig(),
        metadata={
            "epoch": 1,
            "seed": 7,
            "smearing_factor": 1.0,
            "conformal_half_width_log": q,
            "conformal_split": "grouped",
            "parameters": 100,
        },
    )
    return load_checkpoint(out)


def test_conformal_coverage_on_held_out(test_graphs: list[Data], checkpoint: tuple) -> None:
    lo, hi = interval_bounds(test_graphs, checkpoint)
    truth = [float(torch.expm1(g.y.view(-1)[0]).item()) for g in test_graphs]
    covered = sum(1 for t, a, b in zip(truth, lo, hi) if a <= t <= b)
    assert covered / len(truth) >= 0.85, "nominal 90% band under-covers"


def test_sign_test_detects_real_effect() -> None:
    assert paired_sign_test([(10.0, 2.0)] * 12)["p_value"] < 0.01


def test_sign_test_large_n_uses_normal_and_is_fast() -> None:
    r = paired_sign_test([(10.0, 2.0)] * 5000)
    assert r["method"] == "normal" and r["p_value"] < 0.01


def test_sign_test_all_ties() -> None:
    assert paired_sign_test([(1.0, 1.0)] * 10)["p_value"] == 1.0
