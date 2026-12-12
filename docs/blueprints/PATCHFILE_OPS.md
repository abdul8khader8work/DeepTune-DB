# PATCHFILE: OPS

> **Design specification, v1 — shipped.** This specification was executed as
> written; see [`docs/phase-4-integration.md`](../phase-4-integration.md) for the
> verification record and `docs/README.md` for file-naming notes.
**Scope:** verified items 22, 23, 24, 25, 29, 30.
**Prerequisite:** none. O3b requires O2. Everything else ships alone.

| Task | Item | Ships alone | Dependency |
|---|---|---|---|
| O1 CI workflow | 22 | yes | — |
| O2 Alembic baseline | 23 | yes | — |
| O3a socket subject (in-memory) | 24 | yes | — |
| O3b socket subject (persisted) | 24 | no | O2 |
| O3c stream ticket (token out of URL) | 25 | yes | O3a |
| O4 docx purge | 29 | yes | — |
| O5 generated README metrics | 30 | yes | — |

**Ship order:** O1 → O4 → O5 → O2 → O3a → O3c → O3b.
O1 first so it gates everything after it.

---

## READ FIRST — bind real names before editing

- `apps/api/src/core/security.py` — what `decode_access_token` returns (claims dict? object? does it expose `sub`?)
- `apps/api/src/cli/token.py` — it already accepts `--subject`; confirm the claim key it writes
- `apps/api/src/services/runs.py` — `RunRegistry` record shape; where a run is created
- `apps/api/src/db/run_archive.py` — **does it persist a result JSON?** `metadata.sql` has no such column; the Phase-4 commit claims it does. Resolve this contradiction before writing the Alembic baseline.
- `apps/api/src/api/v1/queries.py` — where the JWT subject is available at run creation
- `apps/api/requirements-dev.txt`, `packages/ml-engine/requirements-dev.txt` — is there a Python linter configured? Do not invent one.
- `apps/api/tests/` — which tests need a live Postgres? Unknown. Needed for O1's job split.
- `git ls-files docs/blueprints` — the web listing may be truncated; enumerate before purging.

---

## O1 — CI workflow (item 22)

**New file:** `.github/workflows/ci.yml`

```yaml
name: ci
on:
  push: { branches: [main] }
  pull_request:

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

jobs:
  web:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: apps/web } }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: "20", cache: npm, cache-dependency-path: apps/web/package-lock.json }
      - run: npm ci
      - run: npm run typecheck
      - run: npm run lint
      - run: npm run build
      # Present only once PATCHFILE_UI lands. Guard with a file check so this
      # workflow does not fail before that patch exists.
      - name: ui guards
        run: |
          if [ -f scripts/ui-guards.mjs ]; then npm run guards; else echo "skip: no guards yet"; fi

  api:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: apps/api } }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11", cache: pip }
      - name: install
        run: |
          python -m pip install -U pip
          pip install -r requirements-dev.txt
      # Unit tests only. Tests needing a live Postgres are marked `integration`
      # and run in the job below. If no such marker exists yet, add it to the
      # DB-dependent tests rather than letting CI fail on connection refused.
      - run: python -m pytest -m "not integration" -q

  ml-engine:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: packages/ml-engine } }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11", cache: pip }
      - name: install cpu torch
        run: |
          python -m pip install -U pip
          pip install torch --index-url https://download.pytorch.org/whl/cpu
          pip install -r requirements-dev.txt
      - run: PYTHONPATH=src python -m pytest -q

  docs-consistency:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - name: no binary blueprints tracked
        run: |
          if git ls-files | grep -Ei '\.(docx|xlsx|pdf|html)$'; then
            echo "::error::binary blueprint tracked in git"; exit 1
          fi
      - name: readme metrics match artifact
        run: python scripts/render_metrics.py --check
```

**Three things this workflow deliberately does not do:**
- **No ONNX parity claim.** Weights are git-ignored; CI has no checkpoint. Parity is verified locally by `make ml-export`. Do not add a step that implies otherwise.
- **No Python lint step** unless a linter is already configured. Adding `ruff` is a separate decision, not a silent dependency.
- **No branch protection.** That is a GitHub repo setting, not YAML. Enable it manually: Settings → Branches → require `web`, `api`, `ml-engine`, `docs-consistency` before merge.

**Integration job (add once markers exist):** the shadow DB needs `hypopg`, which is built from `infra/shadow_db/Dockerfile` — a stock `postgres:16` service container will not have it. Either build that image in a job step and run it detached, or install `postgresql-16-hypopg` from PGDG. Do not point integration tests at a plain postgres service and expect hypopg.

**Test:** the workflow file exists and the first push runs four jobs.
**Before:** `.github/workflows` 404. **After:** four green checks on `main`.

---

## O2 — Alembic baseline (item 23)

**Resolve first:** `run_archive.py` vs `metadata.sql`. If the archive writes columns that the init SQL does not create, the baseline must reflect **what the code actually writes**, not what the SQL file says. Read it before generating.

**New files:** `apps/api/alembic.ini`, `apps/api/migrations/env.py`,
`apps/api/migrations/versions/0001_baseline.py`

`0001_baseline` reproduces the current schema exactly, idempotently, so it is a
no-op against a Docker-initialized database:

```python
"""baseline: matches infra/postgres/metadata.sql as shipped"""
from alembic import op

revision = "0001_baseline"
down_revision = None

def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS target_databases (
            connection_id UUID PRIMARY KEY,
            encrypted_dsn TEXT NOT NULL,
            ssl_mode      TEXT NOT NULL DEFAULT 'prefer',
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS analysis_runs (
            run_id        UUID PRIMARY KEY,
            connection_id UUID NOT NULL,
            status        TEXT NOT NULL,
            progress      INTEGER NOT NULL DEFAULT 0,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)

def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS analysis_runs")
    op.execute("DROP TABLE IF EXISTS target_databases")
```

`env.py` uses the async pattern (the codebase is `asyncpg`, no ORM):
```python
from sqlalchemy.ext.asyncio import async_engine_from_config
# standard alembic async template: run_async_migrations() with
# context.run_sync(do_run_migrations); url from METADATA_DB_DSN env var.
```

**Wiring:** run `alembic upgrade head` in the FastAPI `lifespan`, before the
engine loads. Keep `metadata.sql` on the Docker entrypoint for fresh volumes —
`0001` no-ops there and stamps the version. Existing volumes get stamped on
first boot. One source of truth going forward: **new changes are migrations,
never edits to `metadata.sql`.**

**Tests:** `apps/api/tests/test_migrations.py`
```python
@pytest.mark.integration
async def test_upgrade_head_on_empty_db_matches_init_sql(clean_db):
    await run_alembic("upgrade", "head")
    cols = await clean_db.fetch("""
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema='public' ORDER BY table_name, ordinal_position
    """)
    assert {r["table_name"] for r in cols} >= {"target_databases", "analysis_runs"}

def test_single_head():
    heads = subprocess.check_output(["alembic", "heads"]).decode().split()
    assert len([h for h in heads if h]) == 1
```
**Before:** no `alembic.ini` → command fails. **After:** one head, upgrade reproduces the schema.

---

## O3a — Socket subject check, in-memory (item 24)

**`apps/api/src/services/runs.py`:** add `subject: str | None` to the run record.
Set it at creation from the JWT subject available in `POST /queries/analyze`.
No schema change — the registry is in-memory with a TTL.

**`apps/api/src/api/v1/sockets.py`:** replace `socket_authorised`.

```python
def socket_subject(websocket: WebSocket, state: AppState) -> str | None:
    """Return the authenticated subject, or None. Never bypass on demo_mode."""
    if not state.settings.auth_enabled:
        return "anonymous"          # explicit opt-out, not a silent demo hole
    token = websocket.query_params.get("token")
    if not token:
        return None
    try:
        claims = decode_access_token(token, state.settings)
    except ApiError:
        return None
    # BIND: read core/security.py for the real return shape and claim key.
    return claims.get("sub") if isinstance(claims, dict) else getattr(claims, "sub", None)


def socket_may_read(subject: str | None, run_subject: str | None) -> bool:
    if subject is None:
        return False
    if run_subject is None:
        # Run predates ownership tagging. Fail closed rather than guess.
        return False
    return subject == run_subject
```

In both `/ws/optimize/{run_id}` and `/ws/copilot/{run_id}`:
```python
    subject = socket_subject(websocket, state)
    if subject is None:
        await websocket.close(code=WS_UNAUTHORIZED); return
    run = state.runs.get(run_id)
    if run is None:
        await websocket.close(code=WS_NOT_FOUND); return
    if not socket_may_read(subject, run.subject):
        await websocket.close(code=WS_FORBIDDEN); return   # new: 4403
```
Add `WS_FORBIDDEN = 4403` to the module and to the docstring's wire contract.

**Removing the `demo_mode` bypass:** the demo frontend already auto-injects a
token, so the demo path authenticates normally. Nothing about the one-click
experience changes; the unconditional `return True` simply goes away.

**Tests:** `apps/api/tests/test_socket_authz.py`
```python
async def test_other_subject_is_forbidden(client, token_a, token_b):
    run_id = await create_run(client, token_a)
    async with ws_connect(client, run_id, token_b) as ws:
        assert (await ws.receive())["code"] == 4403

async def test_demo_mode_does_not_bypass(client_demo, run_id):
    async with ws_connect(client_demo, run_id, token=None) as ws:
        assert (await ws.receive())["code"] == 4401

async def test_owner_is_allowed(client, token_a):
    run_id = await create_run(client, token_a)
    async with ws_connect(client, run_id, token_a) as ws:
        assert (await ws.receive())["type"] != "websocket.close"
```
**Before:** all three pass through — no subject comparison exists.
**After:** 4403 / 4401 / allowed.

## O3b — Persisted ownership (needs O2)

`0002_run_subject.py`:
```python
def upgrade() -> None:
    op.execute("ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS subject TEXT")
    op.execute("CREATE INDEX IF NOT EXISTS idx_runs_subject ON analysis_runs(subject)")

def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_runs_subject")
    op.execute("ALTER TABLE analysis_runs DROP COLUMN IF EXISTS subject")
```
Existing rows have `subject = NULL` → `socket_may_read` fails closed on them.
That is correct: an untagged historical run should not be readable by anyone.
Document it; do not backfill with a guess.

## O3c — Stream ticket: get the bearer out of the URL (item 25)

**New endpoint:** `POST /api/v1/runs/{run_id}/stream-ticket`
Authenticated by the normal `Authorization` header. Checks run ownership, then
returns a single-use ticket bound to `(run_id, subject)`, TTL 30s.

```python
@dataclass(frozen=True)
class Ticket:
    run_id: str
    subject: str
    expires_at: float

_TICKETS: dict[str, Ticket] = {}   # process-local, matches the run registry

def issue_ticket(run_id: str, subject: str) -> str:
    t = secrets.token_urlsafe(24)
    _TICKETS[t] = Ticket(run_id, subject, time.monotonic() + 30.0)
    return t

def consume_ticket(t: str, run_id: str) -> str | None:
    rec = _TICKETS.pop(t, None)          # single use
    if rec is None or rec.expires_at < time.monotonic():
        return None
    if rec.run_id != run_id:
        return None
    return rec.subject
```

`sockets.py` accepts `?ticket=` and calls `consume_ticket`. A leaked ticket in
an access log is single-use, 30-second-lived, and bound to one run — unlike a
12-hour bearer.

**`apps/web/src/lib/api.ts`:** replace `socketUrl`'s token append.
```ts
async function socketUrl(path: string, runId: string): Promise<string> {
  const base = (process.env.NEXT_PUBLIC_WS_URL ?? API_BASE_URL.replace(/^http/, "ws")).replace(/\/$/, "");
  const { ticket } = await post<{ ticket: string }>(`${V1}/runs/${encodeURIComponent(runId)}/stream-ticket`, {});
  return `${base}${path}?ticket=${encodeURIComponent(ticket)}`;
}
```
`copilotSocketUrl` / `optimizeSocketUrl` become async; update their two call
sites. Frontend and backend ship together, so switch atomically — do not keep
`?token=` as a fallback, that leaves the hole open.

**Also:** set uvicorn `--no-access-log` on the socket paths, or configure the
access-log format to redact query strings. Tickets are short-lived; belt and
braces costs nothing.

**Tests:**
```python
async def test_ticket_is_single_use(client, token_a):
    run_id = await create_run(client, token_a)
    t = await get_ticket(client, token_a, run_id)
    async with ws_connect_ticket(client, run_id, t): pass
    async with ws_connect_ticket(client, run_id, t) as ws:
        assert (await ws.receive())["code"] == 4401

async def test_ticket_bound_to_run(client, token_a):
    a, b = await create_run(...), await create_run(...)
    t = await get_ticket(client, token_a, a)
    async with ws_connect_ticket(client, b, t) as ws:
        assert (await ws.receive())["code"] == 4401

def test_bearer_no_longer_in_ws_url():
    src = open("apps/web/src/lib/api.ts").read()
    assert "?token=" not in src
```

---

## O4 — Purge binary blueprints (item 29)

**Enumerate first — the web listing may be truncated:**
```bash
git ls-files | grep -Ei '\.(docx|xlsx|pdf|html)$'
```

**Convert before deleting.** `REVIEWER_AND_ENFORCER.md` already exists alongside
its `.docx` twin, so that content is safe. `Patch_file_final_demo.docx` has no
`.md` twin — convert it to `docs/blueprints/PATCHFILE_FINAL_DEMO.md` first, or
move it outside the repo. Do not delete content that exists nowhere else.

```bash
# after conversion is committed
git rm --cached docs/blueprints/*.docx
cat >> .gitignore <<'EOF'
*.docx
*.xlsx
*.pdf
*.html
EOF
git add .gitignore docs/blueprints/*.md
git commit -m "chore: untrack binary blueprints; markdown is the source of truth"
```

**Do not rewrite history.** `git rm --cached` removes them from HEAD; the blobs
stay in history. `git filter-repo` / BFG would rewrite every SHA and break any
existing clone. That is a disruptive operation with no benefit at this stage.
Untrack now; note history rewrite as optional future cleanup.

**Test:** the `docs-consistency` job's first step.
**Before:** `git ls-files` matches `.docx` → job fails. **After:** no matches.

---

## O5 — Generated README metrics (item 30)

Three different ρ values are in the repo today: README Phase 3 says `0.961`,
the Phase-4 commit says `0.9699`, the Roadmap says `0.97`. Earlier commits also
cite `0.9643` and `0.9609`. Test counts are stale too: the layout block says
68 API / 79 ml-engine; the latest commit says 106 / 85.

**New file:** `artifacts/metrics.json` — tracked, small, the single source.
```json
{
  "generated_at": "2026-12-12T00:00:00Z",
  "checkpoint": "demo-final.pt",
  "split_method": "random",
  "spearman_rho_test": 0.9699,
  "spearman_rho_tier3": 0.956,
  "mae_ms": 141.0,
  "median_q_error": 1.11,
  "smearing_factor": 1.0813,
  "parameters": 96514,
  "onnx_median_ms": 0.28,
  "tests": { "api": 106, "ml_engine": 85 }
}
```
Record `split_method` honestly. After the modelling patch's grouped split lands,
this field changes and ρ will drop — that is the patch working, not a regression.

**New file:** `scripts/render_metrics.py`
```python
"""Render README metric blocks from artifacts/metrics.json.

--check regenerates in memory and diffs against the committed README.
It verifies CONSISTENCY, not correctness: CI has no checkpoint and no database,
so it cannot confirm the numbers themselves. That is a local `make metrics` run.
"""
import json, re, sys, pathlib

BEGIN = "<!-- BEGIN GENERATED METRICS -->"
END   = "<!-- END GENERATED METRICS -->"

def render(m: dict) -> str:
    return (
        f"{BEGIN}\n"
        f"| metric | value |\n|---|---|\n"
        f"| Spearman ρ (test, {m['split_method']} split) | {m['spearman_rho_test']} |\n"
        f"| Spearman ρ (tier 3) | {m['spearman_rho_tier3']} |\n"
        f"| MAE | {m['mae_ms']} ms |\n"
        f"| median Q-error | {m['median_q_error']} |\n"
        f"| Duan smearing S | {m['smearing_factor']} |\n"
        f"| parameters | {m['parameters']:,} |\n"
        f"| ONNX median inference | {m['onnx_median_ms']} ms |\n"
        f"| tests (api / ml-engine) | {m['tests']['api']} / {m['tests']['ml_engine']} |\n"
        f"{END}"
    )

readme = pathlib.Path("README.md")
text = readme.read_text()
block = render(json.loads(pathlib.Path("artifacts/metrics.json").read_text()))
new = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, text, flags=re.S)

if "--check" in sys.argv:
    sys.exit(0 if new == text else 1)
readme.write_text(new)
```

**README:** insert the marker pair once, and **delete every hand-written ρ,
MAE, parameter count and test count** from Phase 3, Phase 4, the Roadmap and the
layout block. A generator that only adds a table while the old prose numbers
survive fixes nothing.

**Makefile:** `metrics:` runs both suites, writes `artifacts/metrics.json`, then
`python scripts/render_metrics.py`.

**Test:** the `docs-consistency` job's second step.
**Before:** no script, markers absent → fail. **After:** `--check` exits 0;
editing a number by hand makes it exit 1.

---

## Acceptance

```bash
# CI
git push origin main            # four jobs green

# migrations
cd apps/api && alembic heads && alembic upgrade head && alembic current

# authz
cd apps/api && python -m pytest tests/test_socket_authz.py -v

# docs
git ls-files | grep -Ei '\.(docx|xlsx|pdf|html)$'   # must print nothing
python scripts/render_metrics.py --check            # must exit 0

# no regressions
cd apps/api && python -m pytest -m "not integration"
cd packages/ml-engine && PYTHONPATH=src python -m pytest
cd apps/web && npm run typecheck && npm run lint && npm run build
```

Manual: mint two tokens with different `--subject`, open a run owned by A, try
to subscribe with B → close code 4403. Confirm the WS URL contains `?ticket=`,
not `?token=`. Replay a used ticket → 4401.

## Out of scope
- History rewrite for the purged binaries.
- Branch protection (a GitHub setting, not a file).
- Confidence calibration, GUC conditioning, Inspector/History, reduced-motion.
- Adding a Python linter where none is configured.
- Multi-user run sharing / teams — `socket_may_read` is strict equality by design.

## Rollback
O1 is a new file; delete it. O2 is additive — `alembic downgrade base` on a
scratch DB only, never on a live one. O3a/c revert together (they share the
ticket path); reverting O3a alone restores the bypass, so revert the pair.
O4 is a `git rm --cached`; restore with `git checkout`. O5 revert by removing
the markers and the script.

## Not verified — bind before editing
`core/security.py` return shape and subject claim key; `RunRegistry` record
shape and creation site; whether `run_archive.py` persists columns absent from
`metadata.sql`; which API tests need a live DB; whether a Python linter is
configured; the full list of tracked binaries.