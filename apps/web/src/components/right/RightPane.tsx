"use client";

import { HistoryTab } from "@/components/right/HistoryTab";
import { InspectorTab } from "@/components/right/InspectorTab";
import { MetricHero } from "@/components/right/MetricHero";
import { RecommendCard } from "@/components/right/RecommendCard";
import { CopilotChat } from "@/components/right/CopilotChat";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export function RightPane() {
  return (
    <aside
      aria-label="Insights and AI copilot"
      className="flex h-full min-h-0 flex-col overflow-hidden bg-surface-1"
    >
      <div className="shrink-0 border-b border-subtle p-3">
        <MetricHero />
      </div>

      <Tabs
        defaultValue="recommendation"
        className="flex min-h-0 flex-1 flex-col"
      >
        <div className="shrink-0 px-3 pt-2">
          <TabsList className="w-full">
            <TabsTrigger value="recommendation">Recommendation</TabsTrigger>
            <TabsTrigger value="copilot">Copilot</TabsTrigger>
            <TabsTrigger value="inspector">Inspector</TabsTrigger>
            <TabsTrigger value="history">History</TabsTrigger>
          </TabsList>
        </div>

        <TabsContent
          value="recommendation"
          className="mt-2 flex min-h-0 flex-1 flex-col"
        >
          <RecommendCard />
        </TabsContent>
        <TabsContent
          value="copilot"
          className="mt-2 flex min-h-0 flex-1 flex-col"
        >
          <CopilotChat />
        </TabsContent>
        <TabsContent
          value="inspector"
          className="mt-2 flex min-h-0 flex-1 flex-col"
        >
          <InspectorTab />
        </TabsContent>
        <TabsContent
          value="history"
          className="mt-2 flex min-h-0 flex-1 flex-col"
        >
          <HistoryTab />
        </TabsContent>
      </Tabs>
    </aside>
  );
}
