"""PyG datasets, loaders, and edge dropout for curriculum training."""

from __future__ import annotations

from collections.abc import Sequence
import logging
import random
from collections import defaultdict

import torch
from torch.utils.data import Dataset
from torch_geometric.data import Data
from torch_geometric.loader import DataLoader

from parsers.explain import plan_to_graph
from parsers.fingerprint import shape_group_id
from parsers.schema import SchemaCatalog
from training.workload import WorkloadSample

logger = logging.getLogger(__name__)


class PlanGraphDataset(Dataset[Data]):
    """A list of labelled PyG graphs ready for mini-batching."""

    def __init__(self, graphs: Sequence[Data]) -> None:
        self.graphs: list[Data] = list(graphs)

    @classmethod
    def from_samples(
        cls, samples: Sequence[WorkloadSample], catalog: SchemaCatalog
    ) -> "PlanGraphDataset":
        graphs = []
        for sample in samples:
            graph = plan_to_graph(
                sample.plan,
                catalog=catalog,
                execution_time_ms=sample.execution_time_ms,
            ).data
            # CORRECTION 1: template provenance first. Shape is a fallback and
            # does NOT collapse baseline/indexed variants of one query.
            group = getattr(sample, "template_id", None)
            if group is None:
                group = shape_group_id(sample.plan["Plan"])
                logger.debug("no template_id; falling back to shape grouping")
            if isinstance(group, str):
                # Hash string template ids to stable int64 (no Python hash()
                # — per-process salted and would make splits irreproducible).
                group = shape_group_id({"Node Type": "template", "Relation Name": str(group)})
            graph.shape_group = torch.tensor([int(group)], dtype=torch.long)
            graphs.append(graph)
        return cls(graphs)

    def __len__(self) -> int:
        return len(self.graphs)

    def __getitem__(self, index: int) -> Data:
        return self.graphs[index]

    @property
    def labels_ms(self) -> list[float]:
        return [
            float(torch.expm1(graph.y.view(-1)[0]).item())
            for graph in self.graphs
            if getattr(graph, "y", None) is not None
        ]


def concat_datasets(*datasets: PlanGraphDataset) -> PlanGraphDataset:
    graphs: list[Data] = []
    for dataset in datasets:
        graphs.extend(dataset.graphs)
    return PlanGraphDataset(graphs)


def _split_random(
    dataset: PlanGraphDataset, val_size: int, seed: int
) -> tuple[PlanGraphDataset, PlanGraphDataset]:
    gen = torch.Generator().manual_seed(seed)
    idx = torch.randperm(len(dataset), generator=gen).tolist()
    return (
        PlanGraphDataset([dataset.graphs[i] for i in idx[val_size:]]),
        PlanGraphDataset([dataset.graphs[i] for i in idx[:val_size]]),
    )


def split_dataset(
    dataset: PlanGraphDataset, val_size: int, seed: int, *, grouped: bool = True
) -> tuple[PlanGraphDataset, PlanGraphDataset]:
    """Group-aware split. Whole groups move; no group appears on both sides.

    Validation size is a target, not exact — groups are indivisible.
    """
    if val_size <= 0 or val_size >= len(dataset):
        raise ValueError("val_size must leave at least one training graph")

    keys = [getattr(g, "shape_group", None) for g in dataset.graphs]
    if not grouped or any(k is None for k in keys):
        logger.warning("shape_group absent; random split (leakage risk)")
        return _split_random(dataset, val_size, seed)

    groups: dict[int, list[int]] = defaultdict(list)
    for i, key in enumerate(keys):
        groups[int(key.item())].append(i)

    order = sorted(groups)
    random.Random(seed).shuffle(order)

    val_idx: list[int] = []
    train_idx: list[int] = []
    for gid in order:
        # CORRECTION 2: V2's clean one-liner, not V1's dead-complexity condition.
        (val_idx if len(val_idx) < val_size else train_idx).extend(groups[gid])

    if not train_idx or not val_idx:
        raise ValueError(
            f"grouped split impossible: {len(groups)} distinct groups for "
            f"{len(dataset)} graphs; lower val_size or diversify the corpus"
        )
    return (
        PlanGraphDataset([dataset.graphs[i] for i in train_idx]),
        PlanGraphDataset([dataset.graphs[i] for i in val_idx]),
    )


def make_loader(
    dataset: PlanGraphDataset,
    batch_size: int = 32,
    shuffle: bool = False,
    seed: int = 0,
) -> DataLoader:
    generator = torch.Generator().manual_seed(seed)
    return DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=shuffle,
        generator=generator,
        num_workers=0,
    )


def apply_edge_dropout(
    batch: Data, probability: float, generator: torch.Generator | None = None
) -> Data:
    """Drop edges during training to reduce overfitting to one plan shape."""
    if probability <= 0 or batch.edge_index.size(1) == 0:
        return batch
    keep = torch.rand(batch.edge_index.size(1), generator=generator) >= probability
    if bool(keep.all()):
        return batch
    dropped = batch.clone()
    dropped.edge_index = batch.edge_index[:, keep]
    if getattr(batch, "edge_attr", None) is not None:
        dropped.edge_attr = batch.edge_attr[keep]
    return dropped
