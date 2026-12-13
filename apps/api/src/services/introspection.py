"""Single-query schema introspection (no N+1)."""

import json
from typing import Any

import asyncpg

from src.schemas.connections import ColumnSchema, TableSchema

_SCHEMA_QUERY = """
SELECT
    t.table_schema,
    t.table_name,
    GREATEST(COALESCE(pc.reltuples, 0), 0)::bigint AS row_estimate,
    COALESCE(pg_total_relation_size(pc.oid), 0)::bigint AS total_bytes,
    json_agg(
        json_build_object(
            'name', c.column_name,
            'data_type', c.data_type,
            'is_nullable', (c.is_nullable = 'YES'),
            'is_primary_key', (pk.column_name IS NOT NULL),
            'existing_indexes', COALESCE(ix.index_names, ARRAY[]::text[]),
            'mcv', COALESCE(ps.mcv, ARRAY[]::text[]),
            'mcf', COALESCE(ps.mcf, ARRAY[]::real[])
        )
        ORDER BY c.ordinal_position
    ) AS columns
FROM information_schema.tables AS t
JOIN information_schema.columns AS c
    ON c.table_schema = t.table_schema
   AND c.table_name = t.table_name
LEFT JOIN pg_namespace AS n
    ON n.nspname = t.table_schema
LEFT JOIN pg_class AS pc
    ON pc.relnamespace = n.oid
   AND pc.relname = t.table_name
LEFT JOIN LATERAL (
    -- pg_catalog, not information_schema: the information_schema constraint
    -- views only expose constraints to the table owner or to a role holding a
    -- privilege other than SELECT. The optimizer connects with a SELECT-only
    -- role, so an information_schema join silently reports every column as
    -- "not a primary key" and the symbolic engine then proposes an index on a
    -- column that is already uniquely indexed.
    SELECT a.attname AS column_name
    FROM pg_index AS i
    JOIN pg_attribute AS a
        ON a.attrelid = i.indrelid
       AND a.attnum = ANY (i.indkey)
    WHERE i.indrelid = pc.oid
      AND i.indisprimary
      AND a.attname = c.column_name
    LIMIT 1
) AS pk ON true
LEFT JOIN LATERAL (
    SELECT array_agg(DISTINCT idx.indexname) AS index_names
    FROM pg_indexes AS idx
    JOIN pg_class AS ic
        ON ic.relname = idx.indexname
    JOIN pg_namespace AS ins
        ON ins.oid = ic.relnamespace
       AND ins.nspname = idx.schemaname
    JOIN pg_index AS ii
        ON ii.indexrelid = ic.oid
    JOIN pg_attribute AS ia
        ON ia.attrelid = ii.indrelid
       AND ia.attnum = ANY (ii.indkey::smallint[])
    WHERE idx.schemaname = t.table_schema
      AND idx.tablename = t.table_name
      AND ia.attname = c.column_name
) AS ix ON true
LEFT JOIN LATERAL (
    -- ``pg_stats.most_common_vals`` is anyarray. PostgreSQL 18 rejects a direct
    -- ``anyarray::text[]`` cast at prepare time (PG 16 accepts it), so hop
    -- through text, which keeps the query portable across both versions.
    SELECT most_common_vals::text::text[] AS mcv, most_common_freqs::real[] AS mcf
    FROM pg_stats
    WHERE schemaname = t.table_schema
      AND tablename = t.table_name
      AND attname = c.column_name
) AS ps ON true
WHERE t.table_type = 'BASE TABLE'
  AND ($1::boolean OR t.table_schema = 'public')
GROUP BY t.table_schema, t.table_name, pc.reltuples, pc.oid
ORDER BY t.table_schema, t.table_name
"""


def _as_list(raw: Any) -> list[Any]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return json.loads(raw)
    return list(raw)


async def fetch_schema(
    conn: asyncpg.Connection, include_system_tables: bool = False
) -> list[TableSchema]:
    rows = await conn.fetch(_SCHEMA_QUERY, include_system_tables)
    tables: list[TableSchema] = []
    for row in rows:
        columns = [
            ColumnSchema(
                name=str(item["name"]),
                data_type=str(item["data_type"]),
                is_nullable=bool(item["is_nullable"]),
                is_primary_key=bool(item["is_primary_key"]),
                existing_indexes=[str(name) for name in item.get("existing_indexes", [])],
            )
            for item in _as_list(row["columns"])
        ]
        tables.append(
            TableSchema(
                name=str(row["table_name"]),
                schema_name=str(row["table_schema"]),
                row_estimate=int(row["row_estimate"]),
                total_bytes=int(row["total_bytes"]),
                columns=columns,
            )
        )
    return tables
