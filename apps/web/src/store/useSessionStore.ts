"use client";

import { create } from "zustand";
import { ApiError, api, storeToken } from "@/lib/api";
import type {
  ConnectionRequest,
  EngineStatus,
  HealthResponse,
  TableSchema,
} from "@/types/api";

/**
 * Demo connection defaults. These match `docker-compose.yml` so the app works
 * with one click; override them with NEXT_PUBLIC_DB_* when pointing elsewhere.
 */
export const DEMO_CONNECTION: ConnectionRequest = {
  host: process.env.NEXT_PUBLIC_DB_HOST ?? "localhost",
  port: Number(process.env.NEXT_PUBLIC_DB_PORT ?? 5432),
  dbname: process.env.NEXT_PUBLIC_DB_NAME ?? "target_db",
  user: process.env.NEXT_PUBLIC_DB_USER ?? "query_optimizer",
  password: process.env.NEXT_PUBLIC_DB_PASSWORD ?? "query_optimizer_dev_password",
  ssl_mode: "prefer",
};

/** Token injected automatically when DEMO_MODE is active (no manual paste needed). */
const DEMO_TOKEN = "demo-dev-token-do-not-use-in-production";

type SessionState = {
  health: HealthResponse | null;
  engine: EngineStatus | null;
  connectionId: string | null;
  databaseName: string | null;
  dbVersion: string | null;
  tables: TableSchema[];
  busy: boolean;
  error: string | null;
  demoMode: boolean;
  demoConnectionId: string | null;
  setToken: (token: string) => void;
  refresh: () => Promise<void>;
  connect: () => Promise<string>;
  connectWith: (payload: ConnectionRequest) => Promise<string>;
  ensureConnection: () => Promise<string>;
};

function describe(error: unknown): string {
  if (error instanceof ApiError) {
    return error.suggestion ? `${error.message} ${error.suggestion}` : error.message;
  }
  return error instanceof Error ? error.message : "Unexpected error";
}

export const useSessionStore = create<SessionState>((set, get) => ({
  health: null,
  engine: null,
  connectionId: null,
  databaseName: null,
  dbVersion: null,
  tables: [],
  busy: false,
  error: null,
  demoMode: false,
  demoConnectionId: null,

  setToken: (token) => {
    storeToken(token);
    void get().refresh();
  },

  refresh: async () => {
    try {
      const [health, engine] = await Promise.all([
        api.health(),
        api.engineStatus(),
      ]);
      // Patch File Final: in demo mode, inject a permanent dev token so the
      // frontend never asks the operator to paste one into localStorage.
      if (health.demo_mode) {
        storeToken(DEMO_TOKEN);
      }
      const demoConnectionId =
        health.demo_mode && health.demo_connection_id
          ? health.demo_connection_id
          : null;
      set({
        health,
        engine,
        demoMode: health.demo_mode,
        demoConnectionId,
        // Patch File Final: in demo mode the backend already auto-connected,
        // so the connection id is known immediately — no modal needed.
        connectionId: demoConnectionId,
        databaseName: demoConnectionId ? DEMO_CONNECTION.dbname : null,
        error: null,
      });
      if (demoConnectionId) {
        // The demo row is live the moment the app mounts: load its schema so
        // the pane stops saying "sample" and the table tree is real.
        try {
          const schema = await api.schema(demoConnectionId);
          set({ tables: schema.tables });
        } catch {
          // Connection is still valid; the schema pane falls back to the sample.
        }
      }
    } catch (error) {
      set({ error: describe(error) });
    }
  },

  connect: async () => {
    // Patch File Final: in demo mode the backend already auto-connected on
    // startup; reuse that connection instead of asking the operator again.
    if (get().demoMode && get().demoConnectionId) {
      const id = get().demoConnectionId!;
      set({ connectionId: id, busy: false, error: null });
      const schema = await api.schema(id);
      set({ tables: schema.tables });
      return id;
    }
    return get().connectWith(DEMO_CONNECTION);
  },

  connectWith: async (payload) => {
    set({ busy: true, error: null });
    try {
      const connection = await api.connect(payload);
      set({
        connectionId: connection.connection_id,
        databaseName: payload.dbname,
        dbVersion: connection.db_version,
        busy: false,
        // A manual connection supersedes the demo shortcut: subsequent runs must
        // use the connection the operator just chose.
        demoMode: false,
        demoConnectionId: null,
      });
      const schema = await api.schema(connection.connection_id);
      set({ tables: schema.tables });
      return connection.connection_id;
    } catch (error) {
      set({ busy: false, error: describe(error) });
      throw error;
    }
  },

  ensureConnection: async () => {
    const existing = get().connectionId;
    if (existing) return existing;
    // The mount-time health probe is what injects the demo credential. Clicking
    // Run before it resolves used to fall through to POST /databases/connect
    // with the stale build-time token in .env.local and return 401.
    if (get().health === null) await get().refresh();
    return get().connect();
  },
}));
