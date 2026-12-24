"use client";

import { useState } from "react";

const MANDATORY_TOOLS = [
  { name: "search_restaurants", desc: "Discover open restaurants matching diet, allergens & city" },
  { name: "get_menu", desc: "Fetch eligible dishes for a restaurant ID" },
  { name: "add_to_cart", desc: "Add, update, remove, or clear cart items with guardrails" },
  { name: "view_cart", desc: "Inspect items, total, remaining budget, and ETA" },
  { name: "preview_order", desc: "Issue short-lived bound confirmation_id" },
  { name: "place_order", desc: "Atomically place simulated order via confirmation_id" },
  { name: "track_order", desc: "Sync simulated order status progression" },
  { name: "cancel_order", desc: "Cancel order while PLACED or ACCEPTED" },
];

const EXAMPLE_PROMPTS = [
  "Find vegetarian dinner options in Pune under ₹400",
  "Show Jain-friendly dishes at R001 without peanuts",
  "Preview my cart and tell me the simulated ETA",
];

export default function McpConnectSection() {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const localEndpoint = "http://127.0.0.1:8000/mcp";

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard errors in restricted contexts
    }
  };

  return (
    <section
      aria-label="Connect Your AI Assistant"
      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-bold text-ink-primary">Connect Your AI Assistant</h2>
            <span className="rounded-full bg-brand-light px-2.5 py-0.5 text-[11px] font-semibold text-brand-hover">
              Streamable HTTP MCP
            </span>
          </div>
          <p className="mt-1 text-xs text-ink-secondary">
            External assistants connect to the exact same guarded <code>/mcp</code> server used by Twiggy Genie.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="rounded-xl border border-slate-200 bg-surface-bg px-3.5 py-2 text-xs font-semibold text-ink-primary hover:border-brand-primary hover:text-brand-primary transition"
        >
          {expanded ? "Hide MCP Details" : "View Setup & Tools"}
        </button>
      </div>

      {/* Compact Endpoint + Auth summary always visible */}
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-surface-bg p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wide text-ink-secondary">
              Local MCP Endpoint
            </span>
            <button
              type="button"
              onClick={() => void handleCopy(localEndpoint)}
              className="rounded-lg border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-semibold text-brand-primary hover:bg-brand-light"
            >
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <code className="mt-1 block truncate text-xs font-mono text-ink-primary">
            {localEndpoint}
          </code>
          <p className="mt-1 text-[11px] text-ink-secondary">
            Production endpoint (Render): <code>https://twiggy-genie-api-kcsb.onrender.com/mcp</code>
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-surface-bg p-3">
          <span className="text-[11px] font-semibold uppercase tracking-wide text-ink-secondary">
            Authentication
          </span>
          <p className="mt-1 text-xs text-ink-primary">
            Mint a scoped token via <code>POST /api/eval/token</code> and send{" "}
            <code>Authorization: Bearer &lt;token&gt;</code> on all MCP requests.
          </p>
        </div>
      </div>

      {/* Verified vs Untested Integration Status */}
      <div className="mt-3 flex flex-wrap gap-2 text-[11px]">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-medium text-status-veg">
          <span className="h-1.5 w-1.5 rounded-full bg-status-veg" aria-hidden="true" />
          Verified: Official Python MCP SDK &amp; LangGraph Genie Agent
        </span>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 font-medium text-ink-secondary">
          <span className="h-1.5 w-1.5 rounded-full bg-slate-400" aria-hidden="true" />
          Documented (Untested in headless CI): MCP Inspector, Cursor, Claude Remote MCP
        </span>
      </div>

      {expanded && (
        <div className="mt-4 space-y-4 border-t border-slate-100 pt-4 animate-fade-in">
          <div>
            <h3 className="text-xs font-bold text-ink-primary mb-2">
              Eight Mandatory MCP Tools
            </h3>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {MANDATORY_TOOLS.map((t) => (
                <div
                  key={t.name}
                  className="rounded-xl border border-slate-200 bg-surface-bg/60 p-2.5 text-xs"
                >
                  <code className="font-semibold text-brand-hover">{t.name}</code>
                  <p className="mt-1 text-[11px] text-ink-secondary">{t.desc}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-surface-bg p-3 text-xs">
              <h3 className="font-bold text-ink-primary mb-1.5">Example Prompts</h3>
              <ul className="space-y-1 text-[11px] text-ink-secondary list-disc list-inside">
                {EXAMPLE_PROMPTS.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-xl border border-slate-200 bg-surface-bg p-3 text-xs">
              <h3 className="font-bold text-ink-primary mb-1.5">Quick Token Command</h3>
              <pre className="overflow-x-auto rounded-lg bg-white p-2 text-[10px] text-ink-primary border border-slate-200">
{`curl -X POST http://127.0.0.1:8000/api/eval/token \\
  -H "Content-Type: application/json" \\
  -d '{"diet":"veg","allergens":["peanut"],"city":"Pune","budget":500}'`}
              </pre>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
