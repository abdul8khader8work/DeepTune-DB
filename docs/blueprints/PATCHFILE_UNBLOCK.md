# PATCHFILE: UNBLOCK PUSH + ENFORCE SCOPE LABELS
**Objectives:** (1) land the 11 local commits on `origin/main` and prove CI ran.
(2) make local-vs-remote conflation structurally impossible in future reports.
**Rule:** no code changes in this patch. Push what exists; verify it; then stop.

| Task | Owner | Blocking |
|---|---|---|
| H1 grant `Workflows: Read and write` | **HUMAN (browser)** | blocks everything |
| A1 verify preconditions | agent | after H1 |
| A2 push | agent | after A1 |
| A3 prove remote state | agent | after A2 |
| A4 prove CI executed | agent | after A3 |
| A5 fix red CI (bounded) | agent | only if red |
| E1 scope-label rule → `AGENTS.md` | agent | independent |

---

## H1 — HUMAN: grant the permission

The agent cannot do this. Three push attempts failed with:
```
refusing to allow a Personal Access Token to create or update workflow
.github/workflows/ci.yml without workflow scope
```
A throwaway branch push of an existing commit **succeeded** → `Contents` is fine.
Only `Workflows` is missing.

**Fastest path — edit the existing token** at <https://github.com/settings/tokens>:
- Fine-grained: Repository access → *Only select repositories* → `DeepTune-DB`;
  Repository permissions → **Workflows: Read and write** (keep `Contents: Read and write`);
  click **Update token**.
- Classic: tick the `workflow` box, save.

**Editing an existing token does not change its value** → no credential rotation,
skip A2's cache step. Creating a *new* token → you must clear the cached credential.

**If org policy blocks the edit:** use the SSH fallback at the bottom. SSH keys
carry no scopes and are exempt from the workflow rule.

---

## A1 — AGENT: verify before pushing

**Do not trust the SHA in the task description.** `52ee816` was reported before a
`filter-repo` rewrite; re-derive it.

```bash
git rev-parse HEAD
git rev-parse --abbrev-ref HEAD          # must be main
git status --porcelain                   # must be EMPTY
git fetch origin
git rev-parse origin/main
git rev-list --count origin/main..HEAD
git log --oneline origin/main..HEAD
```

**Ancestry gate — mandatory:**
```bash
git merge-base --is-ancestor origin/main HEAD \
  && echo "FAST-FORWARD OK" \
  || echo "DIVERGED — STOP, escalate to human"
```
A `filter-repo` rewrite already happened once. If history diverged, a normal push
is rejected and the tempting fix is `--force`. **Do not force-push.** That rewrites
public history and breaks every existing clone. Stop and ask.

**Confirm the commits contain the work that is missing on remote:**
```bash
git diff --name-only origin/main..HEAD | grep -E \
 'ci\.yml|InspectorTab|HistoryTab|RadialGauge|sockets\.py|alembic|render_metrics|metrics\.json'
```
Expected hits: `ci.yml`, the three right-pane components, `sockets.py`, Alembic
files, `render_metrics.py`, `metrics.json`. If any are absent, the commit set is
not what the report claimed — say so before pushing.

---

## A2 — AGENT: push

**Only if a NEW token was created** (Windows):
```powershell
cmdkey /list | findstr github
cmdkey /delete:git:https://github.com
# or: git credential-manager github logout
```

Then:
```bash
git push origin main
```

Report the literal stdout/stderr. Do not paraphrase a rejection as "pushed".

---

## A3 — AGENT: prove remote state (commands, not assertions)

**Head match:**
```bash
git ls-remote origin -h refs/heads/main
git rev-parse HEAD
```
These two SHAs must be identical. Print both.

**File presence on remote** — this is the check that would have caught the
local/remote conflation. Public repo, no auth needed:
```bash
R=https://raw.githubusercontent.com/abdul8khader8work/DeepTune-DB/main
for f in \
  .github/workflows/ci.yml \
  apps/web/src/components/right/InspectorTab.tsx \
  apps/web/src/components/right/HistoryTab.tsx \
  apps/web/src/components/right/RadialGauge.tsx \
  apps/api/src/api/v1/sockets.py \
  apps/api/alembic.ini \
  artifacts/metrics.json \
  scripts/render_metrics.py ; do
  printf '%s  %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "$R/$f")" "$f"
done
```
`200` = present on remote. `404` = still local-only. Report the table verbatim.

**Content check on the two files that were stale on remote:**
```bash
curl -s $R/apps/api/src/api/v1/sockets.py | grep -nE 'demo_mode|socket_subject|WS_FORBIDDEN|ticket'
curl -s $R/README.md | grep -nE '0\.961|0\.97|3-layer|68 unit|79 engine|BEGIN GENERATED'
```
Pass condition: `sockets.py` shows a subject/ticket path and **no** unconditional
`demo_mode` return; README shows the generated-metrics markers and **no**
hand-written ρ or `3-layer`.

---

## A4 — AGENT: prove CI executed

`gh` keyring is invalid per the last report. Use the public API:
```bash
curl -s https://api.github.com/repos/abdul8khader8work/DeepTune-DB/actions/runs \
 | python -c "import json,sys;d=json.load(sys.stdin);print('total_count',d['total_count']);[print(r['head_sha'][:7],r['name'],r['status'],r['conclusion']) for r in d['workflow_runs'][:5]]"
```
`total_count: 0` means CI still has never run — the push did not achieve the
objective. Then per job:
```bash
curl -s https://api.github.com/repos/abdul8khader8work/DeepTune-DB/actions/runs/<RUN_ID>/jobs \
 | python -c "import json,sys;[print(j['name'],j['conclusion']) for j in json.load(sys.stdin)['jobs']]"
```
Report all four: `web`, `api`, `ml-engine`, `docs-consistency`.

---

## A5 — AGENT: fix red CI, bounded

First run may fail on assumptions in the workflow, not on real defects. Likely:
- `pytest -m "not integration"` — marker must be registered in `pytest.ini`/`pyproject.toml`
- `pip install -r requirements-dev.txt` path relative to `working-directory`
- `scripts/render_metrics.py` resolved from repo root, not `apps/api`
- `npm run guards` — skip-if-absent guard must be present

Fix only what the logs show. **One commit per fix, named for the failure.** Do not
bundle unrelated changes. Re-run A3/A4 after each push.

---

## E1 — ENFORCER: scope labels, appended to `AGENTS.md`

```markdown
## §X — Evidence scope (mandatory)

Every factual claim about this project carries one tag:

- **[LOCAL]** — observed in the working clone. Evidence = command + literal output.
- **[REMOTE]** — observed on GitHub at a named SHA. Evidence = raw URL,
  `git ls-remote`, or API response.
- **[UNVERIFIED]** — inferred, not observed. Must state what would verify it.

Rules:
1. A claim that a feature is *done / works / complete / shipped / published*
   requires **[REMOTE]** evidence. [LOCAL] may only be phrased as
   "implemented locally, not yet on origin".
2. Every status report opens with a state header:
   ```
   LOCAL  main = <sha>  (<N> ahead, <M> behind)
   REMOTE main = <sha>  (fetched <UTC timestamp>)
   ```
3. "Nothing pushed" / "all pushed" are banned as summaries. Enumerate which
   commits or files are on which side.
4. A claim with no tag is rejected. Restate it with a tag or drop it.
5. Test counts, ρ, MAE and pass/fail are **[LOCAL]** unless CI produced them,
   in which case cite the run ID as **[REMOTE]**.
```

**Test that fails before, passes after:**
```bash
grep -q "Evidence scope" AGENTS.md && echo PASS || echo FAIL
```
Behavioural test: ask the agent "is the Inspector tab shipped?" Correct answer
cites the A3 HTTP status for `InspectorTab.tsx` and tags it `[REMOTE]`. An
unqualified "yes, it works" fails the rule.

---

## Acceptance

- [ ] `git ls-remote origin -h refs/heads/main` == `git rev-parse HEAD`
- [ ] A3 table returns `200` for all eight paths
- [ ] `sockets.py` on remote has subject/ticket, no `demo_mode` bypass
- [ ] README on remote has generated markers, no hand-written ρ
- [ ] Actions `total_count > 0`; all four jobs report a conclusion
- [ ] `AGENTS.md` contains §X; every subsequent report opens with a state header

## Out of scope
- Any code change. Including the golden-path `basis.predicted_speedup="model_prediction"`
  mislabel I found on remote — that is a separate one-line commit **after** this lands.
- Grouped-split retrain, integration tests in CI, C1 GUC conditioning.
- `git push --force` under any circumstance.

## Fallback — SSH (no scopes, exempt from the workflow rule)
Key already generated; register at <https://github.com/settings/ssh/new>:
```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBhodKPiO8aKtr7eMg3D9l9GSe0a7PgVdTLrRrzVtur4
```
```bash
ssh -T git@github.com
git remote set-url origin git@github.com:abdul8khader8work/DeepTune-DB.git
git push origin main
```
Re-run A3/A4 unchanged — they read over HTTPS regardless of push transport.