"""Every heuristic formula is labelled as an estimate."""

from src.schemas.connections import ColumnSchema, TableSchema
from src.services.recommender import recommend_indexes
from src.services.sql_guard import validate_sql


def _table(name: str, columns: list[str], rows: int) -> TableSchema:
    return TableSchema(
        name=name,
        schema_name="public",
        row_estimate=rows,
        columns=[
            ColumnSchema(
                name=column,
                data_type="text",
                is_nullable=True,
                is_primary_key=False,
                existing_indexes=[],
            )
            for column in columns
        ],
    )


SAMPLE_VALIDATED_SQL = validate_sql(
    """
    SELECT o.id, u.email
    FROM public.orders AS o
    JOIN public.users AS u ON u.id = o.user_id
    WHERE o.status = 'paid' AND o.created_at > now() - interval '1 day'
    ORDER BY o.created_at DESC
    """,
    10_000,
)

SAMPLE_TABLES = [
    _table("orders", ["id", "user_id", "status", "created_at"], 250_000),
    _table("users", ["id", "email"], 10_000),
]


def test_heuristic_recommendation_labels_all_estimates():
    recs = recommend_indexes(SAMPLE_VALIDATED_SQL, SAMPLE_TABLES, "balanced")
    assert recs, "fixture must yield at least one candidate"
    for rec in recs:
        assert rec.basis.storage == "heuristic_estimate"
        assert rec.basis.write_impact == "heuristic_estimate"
        assert rec.basis.confidence == "heuristic_estimate"
        assert rec.basis.predicted_speedup == "heuristic_estimate"
