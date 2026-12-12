/**
 * Local run history for the right-pane History tab.
 *
 * The API keeps the durable archive (metadata DB), but the demo must show past
 * runs even when the API is unreachable or the token is not set. Entries live in
 * `localStorage`, are capped, and every read is defensive: a corrupt or
 * foreign-version blob is treated as empty rather than crashing the pane.
 */

import type { AnalysisResult, OptimizationGoal } from "@/types/api";

export const HISTORY_KEY = "deeptune.history.v1";
export const HISTORY_LIMIT = 20;

export interface HistoryEntry {
  runId: string;
  sql: string;
  goal: OptimizationGoal;
  engine: "gnn" | "heuristic";
  beforeMs: number;
  afterMs: number;
  reductionPct: number;
  speedup: number;
  /** ISO-8601 timestamp. */
  createdAt: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isEntry(value: unknown): value is HistoryEntry {
  if (!isRecord(value)) return false;
  return (
    typeof value.runId === "string" &&
    typeof value.sql === "string" &&
    (value.goal === "read_performance" ||
      value.goal === "balanced" ||
      value.goal === "minimal_storage") &&
    (value.engine === "gnn" || value.engine === "heuristic") &&
    typeof value.beforeMs === "number" &&
    typeof value.afterMs === "number" &&
    typeof value.reductionPct === "number" &&
    typeof value.speedup === "number" &&
    typeof value.createdAt === "string"
  );
}

export function loadHistory(): HistoryEntry[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(HISTORY_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isEntry).slice(0, HISTORY_LIMIT);
  } catch {
    // Corrupt JSON or blocked storage: history is best-effort, never fatal.
    return [];
  }
}

export function recordRun(
  result: AnalysisResult,
  sql: string,
  goal: OptimizationGoal,
): HistoryEntry[] {
  const before = result.original_metrics.time_ms ?? 0;
  const after = result.optimized_metrics.time_ms ?? 0;
  const reduction =
    before > 0 ? Math.max(0, ((before - after) / before) * 100) : 0;

  const entry: HistoryEntry = {
    runId: result.run_id,
    sql,
    goal,
    engine: result.engine,
    beforeMs: before,
    afterMs: after,
    reductionPct: Math.round(reduction * 10) / 10,
    speedup: result.speedup_factor,
    createdAt: new Date().toISOString(),
  };

  const next = [
    entry,
    ...loadHistory().filter((item) => item.runId !== entry.runId),
  ].slice(0, HISTORY_LIMIT);

  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(HISTORY_KEY, JSON.stringify(next));
    } catch {
      // Quota exceeded or private mode: keep the in-memory list for this render.
    }
  }
  return next;
}

export function clearHistory(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(HISTORY_KEY);
  } catch {
    // Storage blocked: nothing to clear.
  }
}
