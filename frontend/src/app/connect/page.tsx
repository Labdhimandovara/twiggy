import Link from "next/link";
import McpConnectSection from "@/components/McpConnectSection";

export default function ConnectPage() {
  return (
    <div className="min-h-screen bg-surface-bg text-ink-primary">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3.5 sm:px-6">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-primary text-xs font-extrabold text-white">
              TG
            </div>
            <div>
              <span className="text-base font-extrabold tracking-tight text-ink-primary">
                Twiggy Genie
              </span>
              <p className="text-[11px] text-ink-secondary">Developer MCP Integration</p>
            </div>
          </Link>
          <Link
            href="/"
            className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-ink-primary hover:border-brand-primary hover:text-brand-primary transition"
          >
            ← Back to Ordering
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6 space-y-6">
        <div className="space-y-1">
          <h1 className="text-2xl font-extrabold tracking-tight text-ink-primary">
            Connect Your AI Assistant
          </h1>
          <p className="text-sm text-ink-secondary">
            Connect external MCP-compatible assistants to Twiggy Genie’s guarded commerce server.
          </p>
        </div>
        <McpConnectSection />
      </main>
    </div>
  );
}
