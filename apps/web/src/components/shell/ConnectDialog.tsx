"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Database, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api";
import { DEMO_CONNECTION, useSessionStore } from "@/store/useSessionStore";
import type { ConnectionRequest } from "@/types/api";

type ConnectDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

const SSL_MODES: ConnectionRequest["ssl_mode"][] = [
  "prefer",
  "require",
  "disable",
  "allow",
];

function describe(error: unknown): string {
  if (error instanceof ApiError) {
    return error.suggestion ? `${error.message} ${error.suggestion}` : error.message;
  }
  return error instanceof Error ? error.message : "Could not connect.";
}

/**
 * Real database connection form.
 *
 * `POST /api/v1/databases/connect` validates the credentials by opening a
 * session with the target; a 200 carries the server version, so a successful
 * submit is proof the database answered. The demo row is pre-filled because the
 * bundle already knows its local seed, but every field is editable.
 */
export function ConnectDialog({ open, onOpenChange }: ConnectDialogProps) {
  const connectWith = useSessionStore((state) => state.connectWith);
  const [form, setForm] = useState<ConnectionRequest>(DEMO_CONNECTION);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setError(null);
      setBusy(false);
    }
  }, [open]);

  const update = <Key extends keyof ConnectionRequest>(
    key: Key,
    value: ConnectionRequest[Key],
  ) => setForm((current) => ({ ...current, [key]: value }));

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await connectWith(form);
      onOpenChange(false);
    } catch (cause) {
      setError(describe(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Connect a database"
      description="The API opens a session with these credentials; nothing is written to the target."
    >
      <form onSubmit={submit} className="space-y-3" aria-busy={busy}>
        <div className="grid grid-cols-3 gap-3">
          <label className="col-span-2 space-y-1 text-[11px] text-content-secondary">
            <span>Host</span>
            <Input
              value={form.host}
              onChange={(event) => update("host", event.target.value)}
              autoComplete="off"
              required
            />
          </label>
          <label className="space-y-1 text-[11px] text-content-secondary">
            <span>Port</span>
            <Input
              type="number"
              min={1}
              max={65535}
              value={form.port}
              onChange={(event) => update("port", Number(event.target.value))}
              required
            />
          </label>
        </div>

        <label className="block space-y-1 text-[11px] text-content-secondary">
          <span>Database</span>
          <Input
            value={form.dbname}
            onChange={(event) => update("dbname", event.target.value)}
            autoComplete="off"
            required
          />
        </label>

        <div className="grid grid-cols-2 gap-3">
          <label className="space-y-1 text-[11px] text-content-secondary">
            <span>User</span>
            <Input
              value={form.user}
              onChange={(event) => update("user", event.target.value)}
              autoComplete="username"
              required
            />
          </label>
          <label className="space-y-1 text-[11px] text-content-secondary">
            <span>Password</span>
            <Input
              type="password"
              value={form.password}
              onChange={(event) => update("password", event.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
        </div>

        <label className="block space-y-1 text-[11px] text-content-secondary">
          <span>SSL mode</span>
          <select
            value={form.ssl_mode}
            onChange={(event) =>
              update("ssl_mode", event.target.value as ConnectionRequest["ssl_mode"])
            }
            className="h-8 w-full rounded-sm border border-strong bg-surface-3 px-2 text-[12px] text-content-primary focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ai/60"
          >
            {SSL_MODES.map((mode) => (
              <option key={mode} value={mode}>
                {mode}
              </option>
            ))}
          </select>
        </label>

        {error ? (
          <p role="alert" className="rounded-sm border border-danger/30 bg-danger/10 px-2 py-1.5 text-[11px] text-danger">
            {error}
          </p>
        ) : null}

        <div className="flex items-center justify-between gap-2 pt-1">
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setForm(DEMO_CONNECTION);
              setError(null);
            }}
          >
            Use demo database
          </Button>
          <div className="flex items-center gap-2">
            <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy}>
              {busy ? (
                <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden />
              ) : (
                <Database className="mr-1.5 h-3.5 w-3.5" aria-hidden />
              )}
              {busy ? "Connecting…" : "Connect"}
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
