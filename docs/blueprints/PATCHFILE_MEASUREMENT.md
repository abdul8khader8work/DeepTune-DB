# PATCHFILE: UI

> **Design specification, v1.** This file holds the **UI** specification even
> though its filename says MEASUREMENT — the names drifted during drafting; see
> `docs/README.md`. Partly superseded: the "Connect Database" modal described in
> U4 was removed entirely by the demo-mode work in `PATCHFILE_FINAL_DEMO.md`.
**Scope:** verified items 9, 10, 11, 12, 13, 28.
**Prerequisite:** none. Integrity T1 improves U1/U2 (provenance banner) but is not required.

| Task | Item | Ships alone | Backend needed |
|---|---|---|---|
| U0 guard harness | — | yes | no |
| U1 Inspector + RadialGauge | 9, 11 | yes | no |
| U2 History (client-side) | 10 | yes | no |
| U3 reduced-motion (CSS **and** JS) | 13 | yes | no |
| U4 connect opt-out | 28 | yes | no |
| U5 delete Rewrite chip + doc truth | 12a | yes | no |
| U6 client-side ghost text | 12b | **optional** | no |

**Ship order:** U0 → U3 → U4 → U5 → U1 → U2 → (U6).
U3/U4/U5 are small and independent. U1 before U2 so History can restore into a working Inspector.

---

## READ FIRST — bind real names before editing

- `apps/web/src/lib/tokens.ts` — export shape and accessor (`tokens.x` vs CSS vars). **No hardcoded hex.**
- `apps/web/src/components/right/RightPane.tsx` — how tabs are declared today (2 tabs, not 4)
- `apps/web/src/components/center/QOGraph.tsx` — is there an `onNodeClick`? Does a selection store exist?
- `apps/web/src/store/useGraphStore.ts` — selection state, if any
- `apps/web/src/store/useAnalysisStore.ts` — where a completed result lands (U2 restore target)
- `apps/web/src/store/useSessionStore.ts` lines 54–104 — the demo-mode branch and `DEMO_CONNECTION`
- `apps/web/src/types/api.ts` — exact `ConnectionRequest` field names
- `apps/web/src/components/left/SqlEditor.tsx` — Monaco instance access (U6 only)
- `apps/web/src/styles/globals.css` — existing keyframes (pulse/dash/shimmer may or may not exist)
- `apps/api/src/db/run_archive.py` + `services/runs.py` — **only for U2b**, decides whether a server-side History is possible

---

## U0 — Guard harness (so "fails before" is real)

No frontend test runner is confirmed in this repo. Rather than invent one, mirror
the pattern already used on the Python side (`test_compose_policy.py`): a plain
assertion script over files. Zero new dependencies.

**New file:** `apps/web/scripts/ui-guards.mjs`
```js
import { readFileSync, existsSync } from "node:fs";
import assert from "node:assert/strict";

const SRC = "src";
const read = (p) => readFileSync(`${SRC}/${p}`, "utf8");
const has = (p) => existsSync(`${SRC}/${p}`);

const guards = [
  ["U1 inspector exists", () => assert.ok(has("components/right/InspectorTab.tsx"))],
  ["U1 gauge exists",     () => assert.ok(has("components/right/RadialGauge.tsx"))],
  ["U1 wired into tabs",  () => assert.match(read("components/right/RightPane.tsx"), /InspectorTab/)],
  ["U2 history exists",   () => assert.ok(has("components/right/HistoryTab.tsx"))],
  ["U2 wired into tabs",  () => assert.match(read("components/right/RightPane.tsx"), /HistoryTab/)],
  ["U3 css motion gate",  () => assert.match(read("styles/globals.css"), /prefers-reduced-motion/)],
  ["U3 js motion gate",   () => assert.match(read("components/center/TimeSlider.tsx"), /useReducedMotion|reducedMotion/)],
  ["U4 connect opt-out",  () => assert.match(read("store/useSessionStore.ts"), /userOverride|connectOwn/)],
  ["U5 no rewrite claim", () => assert.doesNotMatch(read("components/right/CopilotChat.tsx"), /Rewrite SQL/i)],
];

let failed = 0;
for (const [name, fn] of guards) {
  try { fn(); console.log(`  ok  ${name}`); }
  catch { failed++; console.error(`FAIL  ${name}`); }
}
process.exit(failed ? 1 : 0);
```

**`apps/web/package.json`:** add `"guards": "node scripts/ui-guards.mjs"`.

**Before:** 9 failures. **After:** 9 ok. Each task below flips its own lines.

---

## U1 — Inspector tab + radial gauge (items 9, 11)

**New file:** `apps/web/src/components/right/RadialGauge.tsx`
```tsx
"use client";
// Bind the token accessor to lib/tokens.ts before use. No hardcoded hex.
import { tokens } from "@/lib/tokens";

export function RadialGauge({
  value, label, size = 64,
}: { value: number | null; label: string; size?: number }) {
  if (value === null || Number.isNaN(value)) {
    return (
      <div role="img" aria-label={`${label}: not available`}
           style={{ width: size, height: size }}
           className="grid place-items-center text-xs text-tertiary">
        n/a
      </div>
    );
  }
  const v = Math.max(0, Math.min(1, value));
  const r = (size - 8) / 2;
  const c = 2 * Math.PI * r;
  return (
    <svg width={size} height={size} role="img"
         aria-label={`${label}: ${Math.round(v * 100)} percent`}>
      <circle cx={size/2} cy={size/2} r={r} fill="none"
              stroke={tokens.border.default} strokeWidth={4} />
      <circle cx={size/2} cy={size/2} r={r} fill="none"
              stroke={tokens.accent.ai} strokeWidth={4} strokeLinecap="round"
              strokeDasharray={c} strokeDashoffset={c * (1 - v)}
              transform={`rotate(-90 ${size/2} ${size/2})`} />
    </svg>
  );
}
```

`value === null` is not a decorative case — the heuristic engine returns
`gnn_attention_score: None` by design. Rendering `0%` there would be a lie.

**New file:** `apps/web/src/components/right/InspectorTab.tsx`
```tsx
"use client";
import { RadialGauge } from "./RadialGauge";
// Bind these to the real stores after reading them.
import { useGraphStore } from "@/store/useGraphStore";
import { useAnalysisStore } from "@/store/useAnalysisStore";

export function InspectorTab() {
  const selectedId = useGraphStore((s) => s.selectedNodeId);
  const result = useAnalysisStore((s) => s.result);

  const node =
    result?.optimized_dag.find((n) => n.id === selectedId) ??
    result?.original_dag.find((n) => n.id === selectedId);

  if (!node) {
    return (
      <p className="p-4 text-xs text-tertiary">
        Select a node in the graph to inspect.
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-3 p-4">
      <header>
        <h2 className="text-sm font-medium">{node.operation_type}</h2>
        <span className="font-mono text-xs text-tertiary">
          {node.relation_name ?? "—"} · {node.id}
        </span>
      </header>

      <dl className="grid grid-cols-2 gap-2 font-mono text-xs tabular-nums">
        <dt className="text-tertiary">cost</dt>
        <dd>{node.estimated_cost.toLocaleString()}</dd>
        <dt className="text-tertiary">est. rows</dt>
        <dd>{node.estimated_rows.toLocaleString()}</dd>
        <dt className="text-tertiary">actual time</dt>
        <dd>{node.actual_time_ms === null ? "not executed" : `${node.actual_time_ms} ms`}</dd>
      </dl>

      <div className="flex items-center gap-3">
        <RadialGauge value={node.gnn_attention_score} label="GNN attention" />
        <p className="text-xs text-tertiary">
          {node.gnn_attention_score === null
            ? "Heuristic engine — no attention produced."
            : "Model focus (attention). Correlational, not causal."}
        </p>
      </div>

      <p className="text-[11px] text-tertiary">
        Buffers, width and selectivity are not in the current API contract.
      </p>
    </div>
  );
}
```

That last line is deliberate. The blueprint promised a buffers stacked bar and
selectivity colouring; `DAGNode` does not carry them. Say so rather than render
zeros.

**Selection wiring.** Read `QOGraph.tsx` / `useGraphStore.ts`. If no selection
state exists, add:
```ts
selectedNodeId: string | null;
setSelectedNode: (id: string | null) => void;
```
and in `QOGraph`:
```tsx
onNodeClick={(_, n) => setSelectedNode(n.id)}
onPaneClick={() => setSelectedNode(null)}
```

**`RightPane.tsx`:** add the tab. Keep the existing two; do not invent a fourth
until U2 lands.

**Guards flipped:** U1 ×3.
**Manual:** click a node → Inspector populates; click canvas → empty state; run
with `ML_ENABLED=false` → gauge reads `n/a`, not `0%`.

---

## U2 — History tab, client-side (item 10)

There is no list endpoint in `lib/api.ts` and `metadata.sql` has no result-JSON
column. Ship history locally; upgrade later if `run_archive.py` turns out to
persist results.

**New file:** `apps/web/src/lib/history.ts`
```ts
import type { AnalysisResult } from "@/types/api";

const KEY = "deeptune.history";
const MAX = 20;

export type HistoryEntry = {
  runId: string;
  at: string;
  beforeMs: number | null;
  afterMs: number | null;
  source: string;          // "live" | "golden_path" once integrity T1 lands
  result: AnalysisResult;
};

export function loadHistory(): HistoryEntry[] {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as HistoryEntry[]) : [];
  } catch { return []; }
}

export function pushHistory(result: AnalysisResult): void {
  const entry: HistoryEntry = {
    runId: result.run_id,
    at: new Date().toISOString(),
    beforeMs: result.original_metrics?.time_ms ?? null,
    afterMs: result.optimized_metrics?.time_ms ?? null,
    source: (result as { source?: string }).source ?? "live",
    result,
  };
  const next = [entry, ...loadHistory().filter((e) => e.runId !== entry.runId)].slice(0, MAX);
  try { localStorage.setItem(KEY, JSON.stringify(next)); }
  catch { /* quota exceeded: drop oldest and retry once */
    try { localStorage.setItem(KEY, JSON.stringify(next.slice(0, 5))); } catch { /* give up */ }
  }
}

export function clearHistory(): void { localStorage.removeItem(KEY); }
```

Call `pushHistory(result)` where the analysis store receives a completed result.
Local-only, same-origin, clearable — note that in the tab footer.

**New file:** `apps/web/src/components/right/HistoryTab.tsx`
```tsx
"use client";
import { useEffect, useState } from "react";
import { loadHistory, clearHistory, type HistoryEntry } from "@/lib/history";
import { useAnalysisStore } from "@/store/useAnalysisStore";

export function HistoryTab() {
  const [items, setItems] = useState<HistoryEntry[]>([]);
  const restore = useAnalysisStore((s) => s.setResult);   // bind real action name

  useEffect(() => { setItems(loadHistory()); }, []);

  if (!items.length) {
    return <p className="p-4 text-xs text-tertiary">No runs yet on this device.</p>;
  }

  return (
    <div className="flex flex-col gap-1 p-2">
      <button className="self-end text-xs text-tertiary hover:text-primary"
              onClick={() => { clearHistory(); setItems([]); }}>
        Clear history
      </button>
      {items.map((e) => (
        <button key={e.runId}
                className="flex items-center justify-between rounded-sm px-2 py-1.5 text-left text-xs hover:bg-surface-hover"
                onClick={() => restore(e.result)}>
          <span className="text-tertiary">{new Date(e.at).toLocaleTimeString()}</span>
          <span className="font-mono tabular-nums">
            {e.beforeMs ?? "—"} → {e.afterMs ?? "—"} ms
          </span>
          {e.source === "golden_path" && (
            <span className="rounded-xs px-1 text-[10px] text-warn">reference</span>
          )}
        </button>
      ))}
      <p className="px-2 pt-2 text-[11px] text-tertiary">
        Stored in this browser only. Not synced to the server.
      </p>
    </div>
  );
}
```

**U2b (optional, gated):** read `run_archive.py` and `runs.py`. Only if a result
payload is genuinely persisted, add `GET /api/v1/queries` + `api.listRuns()` and
merge server rows above local ones. Do not add the endpoint speculatively.

**Guards flipped:** U2 ×2.
**Manual:** run twice → two rows; click a row → DAG restores; refresh → rows persist;
Clear → empty state.

---

## U3 — Reduced motion, both layers (item 13)

**Layer 1 — CSS.** Append to `apps/web/src/styles/globals.css`:
```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.001ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.001ms !important;
    scroll-behavior: auto !important;
  }
}
```
This kills any keyframe pulse/dash/shimmer. It does **not** touch rAF or Framer.

**Layer 2 — JS.** `framer-motion` already exports `useReducedMotion`; no new dep.

`TimeSlider.tsx` — the playback loop is rAF-driven (`PLAYBACK_MS=2500`). Gate it:
```tsx
import { useReducedMotion } from "framer-motion";

const reduced = useReducedMotion();

// inside the play handler, before starting the rAF loop:
if (reduced) {
  morphProgress.set(target);   // snap to the endpoint, no interpolation
  return;                      // do not schedule requestAnimationFrame
}
```

`QONode.tsx` — the tone washes and `AnimatePresence` label swap:
```tsx
const reduced = useReducedMotion();
// pass duration 0 to the tone/opacity transitions when reduced
transition={{ duration: reduced ? 0 : 0.24 }}
// and skip the pulsing class entirely when reduced
```

Keep colour and opacity **state changes** — they carry meaning. Remove only the
interpolation and the infinite loops.

**Guards flipped:** U3 ×2.
**Manual:** OS reduce-motion on → slider snaps instead of animating; no pulsing;
tones still change correctly.

---

## U4 — Connect opt-out (item 28)

**The trap:** `useSessionStore.ts:76` sets `demoMode: health.demo_mode` on every
health poll. A naive "set demoMode=false" button gets clobbered on the next poll.
The override must survive the poll.

**`useSessionStore.ts`:**
```ts
// state
userOverride: boolean;          // add alongside demoMode (line ~31), init false (~54)

// in the health handler (~line 70-80), respect the override:
const overridden = get().userOverride;
set({
  demoMode: overridden ? false : health.demo_mode,
  connectionId: overridden
    ? get().connectionId
    : (health.demo_mode ? health.demo_connection_id : null),
});

// new action
connectOwn: async (payload: ConnectionRequest) => {
  const conn = await api.connect(payload);       // real call, already exists
  set({ userOverride: true, demoMode: false, connectionId: conn.connection_id });
  return conn;
},

exitOverride: () => set({ userOverride: false, connectionId: null }),
```

**New file:** `apps/web/src/components/left/ConnectDialog.tsx`

Fields must match `ConnectionRequest` in `types/api.ts` — read it first. SSL
options are exactly the four `target.py` supports:
```tsx
const SSL_MODES = ["disable", "allow", "prefer", "require"] as const;
```
Do **not** offer `verify-ca` / `verify-full`; `_ssl_argument` does not implement
them (that is item 26, out of scope).

Trigger: a `Connect database` button in `LeftPane.tsx`, visible **always** —
including in demo mode. That is the whole point of the fix.

On success, call the existing `api.schema(connectionId)` path so the tree
renders the user's real tables instead of `DEMO_CONNECTION`'s.

**Guard flipped:** U4.
**Manual:** with `DEMO_MODE=true` on the backend, open the dialog, connect to a
different database, confirm the schema tree changes and stays changed across
several health polls.

---

## U5 — Delete the Rewrite chip and correct the docs (item 12a)

The backend has no rewrite capability: `lib/api.ts` exposes no rewrite or
`suggest_completion` method, and the advisor emits `CREATE INDEX` only.

**`CopilotChat.tsx`:** grep for `Rewrite SQL`. If a quick-prompt chip exists,
delete it. If it does not, this task is a no-op on code — say so in the report
rather than claiming a removal.

**Docs:** in `docs/blueprints/`, mark Upgrade #5 (ghost text + inline diff) and
the `Rewrite SQL` chip as **not implemented**. An absent feature is fine; a
documented promise that the UI cannot keep is not.

**Guard flipped:** U5.

---

## U6 — Client-side ghost text (item 12b, OPTIONAL)

Inline diff needs a rewrite to diff against. None exists — do not build it.
Ghost text can be done entirely client-side from the loaded schema, with no
network call and no backend endpoint.

**`SqlEditor.tsx`:** register an inline-completions provider on the Monaco
instance:
```ts
monaco.languages.registerInlineCompletionsProvider("sql", {
  provideInlineCompletions(model, position) {
    const line = model.getValueInRange({
      startLineNumber: position.lineNumber, startColumn: 1,
      endLineNumber: position.lineNumber, endColumn: position.column,
    });
    const token = /([\w.]+)$/.exec(line)?.[1] ?? "";
    if (token.length < 2) return { items: [] };
    const match = schemaColumns.find((c) => c.startsWith(token));   // from the schema store
    if (!match) return { items: [] };
    return { items: [{ insertText: match.slice(token.length), range: {
      startLineNumber: position.lineNumber, startColumn: position.column,
      endLineNumber: position.lineNumber, endColumn: position.column,
    } }] };
  },
  freeInlineCompletions() {},
});
```
Dispose the provider on unmount. Accept is Monaco's built-in `Tab`.

Skip this task if you would rather keep the surface small. U5 already removed
the false claim; U6 is an upgrade, not a repair.

---

## Acceptance

```bash
cd apps/web
npm run guards          # 9 ok, 0 FAIL
npm run typecheck
npm run lint
npm run build
cd ../api && python -m pytest        # no backend regressions
```

Manual, in one session:
1. Reduce-motion on → slider snaps, no pulse, tones still correct.
2. `DEMO_MODE=true` → `Connect database` still reachable → connect elsewhere →
   schema tree changes and survives health polls.
3. Click a node → Inspector populates. Canvas click → empty state.
4. `ML_ENABLED=false` → gauge shows `n/a`, never `0%`.
5. Two runs → two History rows → restore works → refresh persists → Clear works.
6. No `Rewrite SQL` chip anywhere.

## Out of scope
- Inline SQL diff (no rewrite source exists).
- Buffers / width / selectivity in the Inspector (not in `DAGNode`).
- Server-side History until `run_archive.py` is read.
- `verify-ca` / `verify-full`, SSH bastion, IAM (item 26).
- Confidence calibration, CI, Alembic, ablation attribution.

## Rollback
U1/U2/U6 are additive files plus a tab entry — remove the tab, delete the files.
U3 is a CSS block plus two hooks; revert independently. U4 adds one state flag
and one action; reverting restores the demo-only path. U5 is a deletion — revert
by restoring the chip only if a rewrite backend ever exists.

## Not verified — bind before editing
`tokens.ts` accessor shape; `RightPane` tab mechanism; whether `QOGraph` already
has `onNodeClick` and whether `useGraphStore` has selection state; the analysis
store's setter name; `ConnectionRequest` field names; whether `globals.css`
actually contains pulse/dash/shimmer keyframes; whether a `Rewrite SQL` chip
exists at all; `run_archive.py` persistence (U2b only).