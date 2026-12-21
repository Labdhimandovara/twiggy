"use client";

import { useCallback, useEffect, useState } from "react";

interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
}

type ConnectionState = "checking" | "connected" | "disconnected";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

export default function HomePage() {
  const [state, setState] = useState<ConnectionState>("checking");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const checkBackend = useCallback(async () => {
    setState("checking");
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE_URL}/health`, { cache: "no-store" });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} ${res.statusText}`);
      }
      const data: HealthResponse = await res.json();
      setHealth(data);
      setState("connected");
    } catch (err) {
      setHealth(null);
      setState("disconnected");
      setErrorMsg(err instanceof Error ? err.message : "Unable to reach backend");
    }
  }, []);

  useEffect(() => {
    void checkBackend();
  }, [checkBackend]);

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-6 py-16">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-8 shadow-xl">
        <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-300">
          Phase 0 — Project Foundation
        </div>

        <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
          Twiggy Genie
        </h1>
        <p className="mt-3 text-base text-slate-300">
          AI-powered food ordering platform with deterministic dietary, allergen,
          budget, and confirmation guardrails, accessible via conversational web UI
          and remote MCP tools. Currently under active development.
        </p>

        <section className="mt-8 rounded-xl border border-slate-800 bg-slate-950/60 p-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
                Backend Connectivity
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                Endpoint: <code>{API_BASE_URL}/health</code>
              </p>
            </div>

            <div className="flex items-center gap-3">
              <span
                className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-semibold ${
                  state === "connected"
                    ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                    : state === "checking"
                      ? "bg-sky-500/15 text-sky-300 border border-sky-500/30"
                      : "bg-rose-500/15 text-rose-300 border border-rose-500/30"
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    state === "connected"
                      ? "bg-emerald-400"
                      : state === "checking"
                        ? "animate-pulse bg-sky-400"
                        : "bg-rose-400"
                  }`}
                />
                {state === "connected"
                  ? "Connected"
                  : state === "checking"
                    ? "Checking..."
                    : "Disconnected"}
              </span>

              <button
                type="button"
                onClick={() => void checkBackend()}
                className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
              >
                Re-check
              </button>
            </div>
          </div>

          {health && (
            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-800 pt-4 text-xs sm:grid-cols-4">
              <div>
                <dt className="text-slate-500">Status</dt>
                <dd className="font-mono text-emerald-300">{health.status}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Service</dt>
                <dd className="font-mono text-slate-200">{health.service}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Version</dt>
                <dd className="font-mono text-slate-200">{health.version}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Environment</dt>
                <dd className="font-mono text-slate-200">{health.environment}</dd>
              </div>
            </dl>
          )}

          {errorMsg && (
            <p className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {errorMsg}
            </p>
          )}
        </section>
      </div>
    </main>
  );
}
