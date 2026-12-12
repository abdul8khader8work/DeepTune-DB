"use client";

import { useCallback, useEffect, useState } from "react";
import { History, RotateCcw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  clearHistory,
  loadHistory,
  type HistoryEntry,
} from "@/lib/history";
import { formatMs } from "@/lib/utils";
import { useAnalysisStore } from "@/store/useAnalysisStore";
import { useQueryStore } from "@/store/useQueryStore";

function when(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "unknown time";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function goalLabel(goal: HistoryEntry["goal"]): string {
  return goal.replace(/_/g, " ");
}

function firstLine(sql: string): string {
  const line = sql.split("\n").find((item) => item.trim().length > 0);
  return line?.trim() ?? sql.trim();
}

export function HistoryTab() {
  const result = useAnalysisStore((state) => state.result);
  const setQuery = useQueryStore((state) => state.setQuery);
  const [entries, setEntries] = useState<HistoryEntry[]>([]);

  useEffect(() => {
    setEntries(loadHistory());
  }, [result?.run_id]);

  const restore = useCallback(
    (entry: HistoryEntry) => {
      setQuery(entry.sql);
      toast.success("Query restored from history", {
        description: `Run ${entry.runId.slice(0, 8)} · ${goalLabel(entry.goal)}`,
      });
    },
    [setQuery],
  );

  const reset = useCallback(() => {
    clearHistory();
    setEntries([]);
    toast.success("Local run history cleared");
  }, []);

  if (entries.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
        <History className="h-5 w-5 text-content-disabled" aria-hidden />
        <p className="text-[11px] font-medium text-content-secondary">
          No runs yet
        </p>
        <p className="text-[10px] leading-relaxed text-content-tertiary">
          Completed analyses are stored in this browser (last 20). Run a query
          and press Ctrl+Enter to start the list.
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center justify-between border-b border-subtle px-4 py-2">
        <span className="text-[10px] uppercase tracking-[0.08em] text-content-tertiary">
          {entries.length} run{entries.length === 1 ? "" : "s"} in this browser
        </span>
        <Button
          variant="ghost"
          aria-label="Clear local run history"
          title="Clear local run history"
          onClick={reset}
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden />
        </Button>
      </div>

      <ScrollArea className="min-h-0 flex-1">
        <ul className="space-y-1.5 px-4 py-2.5">
          {entries.map((entry) => (
            <li
              key={entry.runId}
              className="rounded-md border border-subtle bg-surface-2 p-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[10px] text-content-tertiary">
                  {when(entry.createdAt)}
                </span>
                <span className="font-mono text-[9px] text-content-disabled">
                  {entry.runId.slice(0, 8)}
                </span>
              </div>
              <p className="mt-1 truncate font-mono text-[10px] text-content-secondary">
                {firstLine(entry.sql)}
              </p>
              <div className="mt-1.5 flex items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-[9px] text-content-tertiary">
                  <span className="rounded-full border border-strong/60 px-1.5 py-0.5">
                    {goalLabel(entry.goal)}
                  </span>
                  <span className="rounded-full border border-strong/60 px-1.5 py-0.5 uppercase">
                    {entry.engine}
                  </span>
                  <span className="font-mono tabular-nums">
                    {formatMs(entry.beforeMs)} → {formatMs(entry.afterMs)}
                  </span>
                  <span className="font-mono tabular-nums text-ok">
                    −{entry.reductionPct.toFixed(1)}%
                  </span>
                </div>
                <Button
                  variant="ghost"
                  className="shrink-0"
                  onClick={() => restore(entry)}
                  title="Load this query back into the editor"
                >
                  <RotateCcw className="h-3 w-3" aria-hidden />
                  Load
                </Button>
              </div>
            </li>
          ))}
        </ul>
      </ScrollArea>
    </div>
  );
}
