"use client";

import { useMemo } from "react";
import { MousePointerClick, X } from "lucide-react";
import { RadialGauge } from "@/components/right/RadialGauge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { optimizedPlanNodes, planNodes } from "@/lib/mock-plan";
import { toFlow } from "@/lib/plan-adapter";
import { formatCompact, formatMs } from "@/lib/utils";
import { useAnalysisStore } from "@/store/useAnalysisStore";
import { useGraphStore } from "@/store/useGraphStore";
import type { QONodeModel } from "@/types/graph";

function attentionTone(value: number): "ai" | "warn" | "danger" {
  if (value >= 0.6) return "danger";
  if (value >= 0.3) return "warn";
  return "ai";
}

export function InspectorTab() {
  const result = useAnalysisStore((state) => state.result);
  const view = useGraphStore((state) => state.view);
  const selectedNodeId = useGraphStore((state) => state.selectedNodeId);
  const setSelectedNode = useGraphStore((state) => state.setSelectedNode);

  const nodes = useMemo<QONodeModel[]>(() => {
    if (!result) return view === "optimized" ? optimizedPlanNodes : planNodes;
    if (view === "optimized") {
      return toFlow(result.optimized_dag, result.edges).nodes;
    }
    const edges =
      result.original_edges.length > 0 ? result.original_edges : result.edges;
    return toFlow(result.original_dag, edges).nodes;
  }, [result, view]);

  const selected = nodes.find((node) => node.id === selectedNodeId) ?? null;
  const data = selected?.data ?? null;

  if (!data) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
        <MousePointerClick
          className="h-5 w-5 text-content-disabled"
          aria-hidden
        />
        <p className="text-[11px] font-medium text-content-secondary">
          No node selected
        </p>
        <p className="text-[10px] leading-relaxed text-content-tertiary">
          Click a node in the plan to inspect its cost, row estimate and GATv2
          attention score.
        </p>
      </div>
    );
  }

  const attention = data.attention;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-start justify-between gap-2 border-b border-subtle px-4 py-2">
        <div className="min-w-0">
          <h2 className="truncate text-[12px] font-semibold text-content-primary">
            {data.op}
          </h2>
          <p className="truncate font-mono text-[10px] text-content-tertiary">
            {data.relation || "no relation"}
          </p>
        </div>
        <Button
          variant="ghost"
          aria-label="Clear node selection"
          title="Clear node selection"
          onClick={() => setSelectedNode(null)}
        >
          <X className="h-3.5 w-3.5" aria-hidden />
        </Button>
      </div>

      <ScrollArea className="min-h-0 flex-1">
        <div className="space-y-2.5 px-4 py-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="muted">{data.kind}</Badge>
            <Badge variant={view === "optimized" ? "ok" : "info"}>
              {view === "optimized" ? "optimized plan" : "current plan"}
            </Badge>
            {data.bottleneck ? (
              <Badge variant="danger">bottleneck</Badge>
            ) : null}
          </div>

          <div className="flex items-center justify-between gap-3 rounded-md border border-subtle bg-surface-2 p-2.5">
            <dl className="min-w-0 flex-1 space-y-1 text-[10px]">
              <div className="flex items-center justify-between gap-2">
                <dt className="text-content-tertiary">Estimated cost</dt>
                <dd className="font-mono tabular-nums text-content-primary">
                  {data.cost.toFixed(1)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-content-tertiary">Estimated rows</dt>
                <dd className="font-mono tabular-nums text-content-primary">
                  {formatCompact(data.rows)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-content-tertiary">Rows vs plan peak</dt>
                <dd className="font-mono tabular-nums text-content-primary">
                  {Math.round(data.selectivity * 100)}%
                </dd>
              </div>
            </dl>
            {attention === null ? (
              <div className="flex w-[84px] shrink-0 flex-col items-center gap-1">
                <span className="font-mono text-[13px] text-content-disabled">
                  n/a
                </span>
                <span className="text-center text-[9px] uppercase tracking-[0.08em] text-content-tertiary">
                  heuristics
                </span>
              </div>
            ) : (
              <div className="shrink-0">
                <RadialGauge
                  value={attention}
                  label="attention"
                  tone={attentionTone(attention)}
                />
              </div>
            )}
          </div>

          <p className="text-[10px] leading-relaxed text-content-tertiary">
            {attention === null
              ? "The heuristic fallback has no attention map: load the GNN checkpoint to see which node the model blames for cost."
              : "Attention is the normalised GATv2 weight for this node. Values above 60% are flagged as bottlenecks."}
          </p>

          <div className="flex items-center justify-between rounded-md border border-subtle bg-surface-0 px-2.5 py-1.5 text-[10px]">
            <span className="text-content-tertiary">Baseline latency</span>
            <span className="font-mono tabular-nums text-content-secondary">
              {formatMs(result?.original_metrics.time_ms ?? 0)}
            </span>
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}
