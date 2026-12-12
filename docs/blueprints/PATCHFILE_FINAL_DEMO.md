# PATCHFILE FINAL: THE ONE-CLICK DEMO BOOTSTRAP

> **Design specification, v1 — shipped.** Implemented as `start_demo.bat` plus the
> demo-mode auth fallback; see [`docs/phase-4-integration.md`](../phase-4-integration.md).
## DIRECTIVE
You are a Senior Developer Experience (DX) Engineer. The core application is complete, but the manual setup (Docker networking, JWT injection, DB connection modals) is too fragile for a live presentation. Your job is to eradicate all manual setup steps and create a bulletproof "Demo Mode". Do not alter the core ML logic. Wrap the existing app in a foolproof demo shell.
## TASK 1: Kill the Connection Modal &amp; JWT Hack
1. **Hardcode the Demo 
DB:*
* Update the backend to automatically connect to a pre-configured "Demo Target DB" on startup if no connection is provided. The frontend should NEVER show a "Connect Database" modal. 
2. **Auto-Auth (Demo Mode
):*
* Add an environment variable `DEMO_MODE=true`. When true, the 
FastAPI
 backend must bypass JWT validation (or auto-issue a permanent dev token) and the Next.js frontend must auto-inject this token into its headers. I should NEVER have to open 
DevTools
 and paste a token into `
localStorage
` again.
## TASK 2: The "Golden Path" Fallback (Crucial for Demo Survival)
If the Shadow DB (`
hypopg
`) fails to compile, or the GNN weights are missing during the live demo, the app MUST NOT show an error. 
1. Implement a `
MockDemoService
` in the backend. 
2. If the real optimization pipeline fails or times out, silently intercept the request and return a hardcoded, pre-calculated "Golden Path" JSON response (e.g., the `
idx_order_items_product_id
` index with the 183x validated speedup, the exact DAG nodes, and the Duan smearing metrics). 
3. The UI must morph perfectly using this mock data so the presentation never breaks.
## TASK 3: The Windows "One-Click" Launcher
Since I am on Windows and Docker CLI PATH issues are a nightmare, create a file named `start_demo.bat` in the root directory. This script must:
1. Run `docker compose up -d` (or start the local backend if Docker is skipped).
2. Wait/ping `http://localhost:8000/api/v1/health` until it returns 200.
3. Start the frontend via `
npm
 run dev` in the `apps/web` directory.
4. Automatically open `http://localhost:3000` in the default web browser.
5. Print a giant green "DEMO READY" message in the console.
## EXECUTION RULES
- Output the exact code for the `start_demo.bat` file.
- Output the backend modifications for `DEMO_MODE` and the `
MockDemoService
`.
- Ensure the frontend automatically hides the connection UI when `DEMO_MODE` is active.
- Do not ask me for passwords or connection strings. Hardcode the demo credentials in the `.
env.example
` and ensure the app reads them automatically.
