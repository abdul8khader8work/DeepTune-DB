#!/usr/bin/env node
/**
 * UI guards for the final-defense interface.
 *
 * These are existence and wiring assertions, not visual tests: CI has no
 * browser. They fail loudly if the tabbed Inspector/History interface drifts out
 * of the code the way it drifted out of the spec once already.
 *
 * `apps/web/package.json` exposes this as `npm run guards`, and the `web` CI job
 * runs it after the build.
 */

import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..");

const file = (path) => resolve(root, path);
const has = (path) => existsSync(file(path));
const read = (path) => readFileSync(file(path), "utf8");

const checks = [
  [
    "InspectorTab exists",
    () => has("src/components/right/InspectorTab.tsx"),
  ],
  ["HistoryTab exists", () => has("src/components/right/HistoryTab.tsx")],
  ["RadialGauge exists", () => has("src/components/right/RadialGauge.tsx")],
  ["tabs primitive exists", () => has("src/components/ui/tabs.tsx")],
  ["history store exists", () => has("src/lib/history.ts")],
  [
    "RightPane wires InspectorTab",
    () => /InspectorTab/.test(read("src/components/right/RightPane.tsx")),
  ],
  [
    "RightPane wires HistoryTab",
    () => /HistoryTab/.test(read("src/components/right/RightPane.tsx")),
  ],
  [
    "RightPane uses shadcn Tabs",
    () =>
      /from "@\/components\/ui\/tabs"/.test(
        read("src/components/right/RightPane.tsx"),
      ),
  ],
  [
    "RightPane defaults to the recommendation tab",
    () => /defaultValue="recommendation"/.test(read("src/components/right/RightPane.tsx")),
  ],
  [
    "all four tab triggers exist",
    () => {
      const source = read("src/components/right/RightPane.tsx");
      return ["recommendation", "copilot", "inspector", "history"].every((tab) =>
        new RegExp(`value="${tab}"`).test(source),
      );
    },
  ],
  [
    "InspectorTab follows the graph selection",
    () => {
      const source = read("src/components/right/InspectorTab.tsx");
      return /useGraphStore/.test(source) && /selectedNodeId/.test(source);
    },
  ],
  [
    "HistoryTab reads lib/history",
    () => {
      const source = read("src/components/right/HistoryTab.tsx");
      return /from "@\/lib\/history"/.test(source) && /loadHistory/.test(source);
    },
  ],
  [
    "history is capped",
    () => /HISTORY_LIMIT/.test(read("src/lib/history.ts")),
  ],
  [
    "RadialGauge is accessible and dynamic",
    () => {
      const source = read("src/components/right/RadialGauge.tsx");
      return /role="img"/.test(source) && /strokeDasharray/.test(source);
    },
  ],
  [
    "analysis completion records history",
    () => {
      const source = read("src/store/useAnalysisStore.ts");
      return (
        /import \{ recordRun \} from "@\/lib\/history"/.test(source) &&
        /recordRun\(result, sql, goal\)/.test(source)
      );
    },
  ],
];

let failed = 0;
for (const [name, check] of checks) {
  let ok = false;
  try {
    ok = check() === true;
  } catch {
    ok = false;
  }
  if (ok) {
    console.log(`  PASS  ${name}`);
  } else {
    console.error(`  FAIL  ${name}`);
    failed += 1;
  }
}

if (failed > 0) {
  console.error(`\n${failed} UI guard(s) failed.`);
  process.exit(1);
}

console.log(`\n${checks.length} UI guards passed.`);
