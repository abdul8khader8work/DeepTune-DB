# PATCHFILE: GOLDEN BASIS
**Scope:** one mislabelled provenance field in the golden-path payload, plus the
test that should have caught it.
**Prerequisite:** none. Integrity T1 already shipped (`FieldBasis` exists on remote).
**Ship note:** becomes commit 13, rides with the pending push. Does not unblock it.
**Pre-write:** confirm `git status --porcelain` is empty. Close any stale VS Code
tab on repo files before writing.

| Task | Kind | Ships alone |
|---|---|---|
| G1 the one line | verified fix | yes |
| G2 invariant test | verified fix | with G1 |
| G3 same class in heuristic path | **verify first** | conditional |
| G4 fail-closed default | **gated** | conditional |
| G5 explanation tense | cosmetic | optional |

---

## G1 — Correct the basis

**File:** `apps/api/src/services/mock_demo.py`, in `GOLDEN_RECOMMENDATION.basis`

```diff
     basis=FieldBasis(
         storage="heuristic_estimate",
         write_impact="heuristic_estimate",
         confidence="heuristic_estimate",
-        predicted_speedup="model_prediction",
+        predicted_speedup="heuristic_estimate",
     ),
```

Add the reason where a future reader will see it:

```python
    # 1.8 == recommender.py's 1.0 + 0.8 * 1 column. A closed-form formula
    # produced this number, not a GATv2 forward pass. Do not relabel it
    # "model_prediction" without changing where the number comes from.
```

---

## G2 — The test that was missing

**Why it slipped:** integrity T1's test asserts `FieldBasis` **defaults**. The
golden payload *explicitly overrides* `predicted_speedup`, so the default test
passes while the golden is wrong. Test the invariant, not the default.

**File:** `apps/api/tests/test_provenance_contract.py` (append)

```python
def test_golden_claims_no_model_output():
    """A canned payload ran no GNN; it cannot claim model provenance."""
    r = golden_result("run-x")
    assert r.source == "golden_path"
    assert r.engine == "heuristic"
    for rec in r.recommendations:
        assert rec.basis.predicted_speedup != "model_prediction", (
            "golden path ran no forward pass; predicted_speedup must not "
            "claim model_prediction"
        )


def test_golden_predicted_speedup_is_heuristic():
    # 1.8 is recommender.py's 1.0 + 0.8 * len(columns) for one column.
    rec = golden_result("run-x").recommendations[0]
    assert rec.basis.predicted_speedup == "heuristic_estimate"
```

**Before:** both fail. **After:** both pass.

---

## G3 — VERIFY: the same class may exist in the heuristic path

**Not verified by me. Read before changing anything.**

`FieldBasis.predicted_speedup` defaults to `"model_prediction"`. If
`recommender.py` constructs `IndexRecommendation` **without** an explicit
`basis=`, every heuristic recommendation inherits that default and mislabels
its formula-derived speedup as model output — the identical bug, wider.

```bash
grep -n "basis" apps/api/src/services/recommender.py
grep -n "predicted_speedup\|FieldBasis" apps/api/src/services/ml.py
```

**If `recommender.py` has no `basis=` argument**, add it explicitly:

```python
            basis=FieldBasis(
                storage="heuristic_estimate",
                write_impact="heuristic_estimate",
                confidence="heuristic_estimate",
                predicted_speedup="heuristic_estimate",
            ),
```

**Test:**
```python
def test_heuristic_recommendation_claims_no_model_output(
    sample_validated_sql, sample_tables
):
    for rec in recommend_indexes(sample_validated_sql, sample_tables, "balanced"):
        assert rec.basis.predicted_speedup == "heuristic_estimate"
```

**If `recommender.py` already sets `basis` correctly, G3 is a no-op.** Report
that plainly rather than claiming a fix.

---

## G4 — GATED: make the default fail-closed

**Only after G3's greps confirm `services/ml.py` sets `predicted_speedup`
explicitly for the GNN path.** Otherwise this flip silently strips the correct
label from real model output.

**File:** `apps/api/src/schemas/analysis.py`

```diff
 class FieldBasis(StrictModel):
     storage: MetricBasis = "heuristic_estimate"
     write_impact: MetricBasis = "heuristic_estimate"
     confidence: MetricBasis = "heuristic_estimate"
-    predicted_speedup: MetricBasis = "model_prediction"
+    predicted_speedup: MetricBasis = "heuristic_estimate"
```

Rationale: an unlabelled recommendation should not claim model provenance by
default. Silence should mean "unknown/cheap estimate", not "a neural net ran".

**Test:**
```python
def test_field_basis_default_is_fail_closed():
    assert FieldBasis().predicted_speedup == "heuristic_estimate"
```

Does not break T1's `test_recommendation_defaults_mark_estimates` — that test
never asserted this field's default.

---

## G5 — OPTIONAL: explanation tense

Same file. Current text implies *this* request performed the measurement:

```diff
-        "public.order_items.product_id. Measured against a real index in "
-        "the shadow database before it is shown as a recommendation."
+        "public.order_items.product_id. In the reference run this was measured "
+        "against a real index in the shadow database."
```

`source_note` already covers it. This is polish, not a repair.

---

## Acceptance

```bash
cd apps/api
python -m pytest tests/test_provenance_contract.py -v
python -m pytest -m "not integration"        # no regressions
```

After the push lands, confirm on remote — not locally:

```bash
curl -s https://raw.githubusercontent.com/abdul8khader8work/DeepTune-DB/main/apps/api/src/services/mock_demo.py \
  | grep -n 'predicted_speedup'
```
Expect `predicted_speedup="heuristic_estimate"`. Tag the result **[REMOTE]**.

## Out of scope
- The push itself. H1 (`Workflows: Read and write`) is still the blocker.
- Grouped-split retrain, integration tests in CI, UI patch, C1.
- Changing `predicted_speedup_factor=1.8` itself. The number is a faithful
  record of the reference run; only its label was wrong.

## Rollback
G1/G5 are single-string reverts. G2 is a deleted test. G3/G4 revert together —
reverting G4 alone restores a default that G3's explicit basis overrides anyway,
so order does not matter, but revert both for a clean state.

## Not verified — bind before editing
Whether `recommender.py` passes `basis=` (decides G3). Whether `services/ml.py`
sets `predicted_speedup` explicitly for the GNN path (gates G4). The exact
fixture names `sample_validated_sql` / `sample_tables` — reuse whatever the
existing recommender tests use.