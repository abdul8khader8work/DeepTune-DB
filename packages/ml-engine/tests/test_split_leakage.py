"""Grouped split: no template may straddle train/val (leakage check)."""

from __future__ import annotations

from typing import Any

import pytest

from parsers.schema import SchemaCatalog
from training.dataset import PlanGraphDataset, split_dataset
from training.workload import WorkloadSample, build_demo_catalog, generate_workload


def _sample(query_id: str, template_id: str | None, execution_time_ms: float = 1.0) -> WorkloadSample:
    return WorkloadSample(
        query_id=query_id,
        tier=1,
        template_id=template_id,
        plan={"Plan": {"Node Type": "Seq Scan", "Relation Name": "t"}},
        execution_time_ms=execution_time_ms,
    )


@pytest.fixture()
def catalog() -> SchemaCatalog:
    return SchemaCatalog(tables=())


@pytest.fixture()
def corpus_with_repeated_templates() -> tuple[WorkloadSample, ...]:
    """Several templates, each repeated across samples."""
    return tuple(
        _sample(f"t1-{s}-{i:03d}", f"t1-{s}", execution_time_ms=float(i))
        for s in ("a", "b", "c", "d", "e")
        for i in range(3)
    )


@pytest.fixture()
def corpus_with_index_variants() -> tuple[WorkloadSample, ...]:
    """Baseline and indexed variants of one query share a template_id."""
    base_plan = {"Plan": {"Node Type": "Seq Scan", "Relation Name": "orders"}}
    indexed_plan = {
        "Plan": {
            "Node Type": "Index Scan",
            "Relation Name": "orders",
            "Index Name": "idx_orders_status",
        }
    }
    return (
        _sample("v1-base", "t-v1", execution_time_ms=10.0),
        _sample("v1-indexed", "t-v1", execution_time_ms=2.0),
        _sample("v2-base", "t-v2", execution_time_ms=10.0),
        _sample("v2-indexed", "t-v2", execution_time_ms=2.0),
    )


@pytest.fixture()
def corpus() -> tuple[WorkloadSample, ...]:
    return tuple(
        _sample(f"c-{i}", f"t-c-{i % 3}", execution_time_ms=float(i))
        for i in range(9)
    )


@pytest.fixture()
def corpus_of_one_group() -> tuple[WorkloadSample, ...]:
    """All samples share a single template_id — grouped split impossible."""
    return tuple(_sample(f"g-{i}", "t-only", execution_time_ms=float(i)) for i in range(6))


def test_no_group_straddles_the_split(
    corpus_with_repeated_templates: tuple[WorkloadSample, ...],
    catalog: SchemaCatalog,
) -> None:
    ds = PlanGraphDataset.from_samples(corpus_with_repeated_templates, catalog)
    train, val = split_dataset(ds, val_size=4, seed=999)
    key = lambda g: int(g.shape_group.item())
    assert {key(g) for g in train.graphs}.isdisjoint({key(g) for g in val.graphs})


def test_baseline_and_indexed_variants_share_a_group(
    corpus_with_index_variants: tuple[WorkloadSample, ...],
    catalog: SchemaCatalog,
) -> None:
    """The case both source versions missed. Requires template_id."""
    ds = PlanGraphDataset.from_samples(corpus_with_index_variants, catalog)
    train, val = split_dataset(ds, val_size=2, seed=1)
    key = lambda g: int(g.shape_group.item())
    assert {key(g) for g in train.graphs}.isdisjoint({key(g) for g in val.graphs})


def test_grouping_is_reproducible(
    corpus: tuple[WorkloadSample, ...], catalog: SchemaCatalog
) -> None:
    a = split_dataset(PlanGraphDataset.from_samples(corpus, catalog), 4, 7)
    b = split_dataset(PlanGraphDataset.from_samples(corpus, catalog), 4, 7)
    assert [int(g.shape_group.item()) for g in a[1].graphs] == [
        int(g.shape_group.item()) for g in b[1].graphs
    ]


def test_impossible_grouping_raises(
    corpus_of_one_group: tuple[WorkloadSample, ...], catalog: SchemaCatalog
) -> None:
    with pytest.raises(ValueError, match="grouped split impossible"):
        split_dataset(
            PlanGraphDataset.from_samples(corpus_of_one_group, catalog), 4, 1
        )


def test_grouped_split_prevents_structural_leakage() -> None:
    """No structural shape may appear in both the train and val sides.

    This is the end-to-end case: the corpus comes from the real generator, so
    it fails if generate_workload ever collapses provenance per tier again.
    """
    catalog = build_demo_catalog()
    samples: list[WorkloadSample] = []
    for tier in (1, 2, 3):
        samples.extend(generate_workload(tier, 50, 42, catalog).samples)

    ds = PlanGraphDataset.from_samples(samples, catalog)
    train, val = split_dataset(ds, val_size=30, seed=999, grouped=True)

    train_shapes = {int(g.shape_group.item()) for g in train.graphs}
    val_shapes = {int(g.shape_group.item()) for g in val.graphs}
    intersection = train_shapes & val_shapes
    assert not intersection, (
        f"Data leakage detected! {len(intersection)} query shapes appear in "
        f"both train and val sets. Grouped split failed to isolate structures."
    )


def test_template_id_granularity() -> None:
    """generate_workload must group by shape, not by tier."""
    catalog = build_demo_catalog()
    samples = generate_workload(3, 100, 123, catalog).samples

    unique_ids = {s.template_id for s in samples}
    # A per-tier id would yield exactly 1.
    assert len(unique_ids) > 10, (
        f"Template ids are too coarse ({len(unique_ids)} unique ids for 100 "
        f"samples); expected structural granularity, got per-tier grouping."
    )
