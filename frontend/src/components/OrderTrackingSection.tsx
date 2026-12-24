"use client";

import { useEffect, useState } from "react";
import { OrderOut } from "@/lib/api";

const TIMELINE_STEPS = [
  { key: "PLACED", label: "Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "Out for Delivery" },
  { key: "DELIVERED", label: "Delivered" },
] as const;

interface OrderTrackingSectionProps {
  orders: OrderOut[];
  onRefreshAll: () => Promise<void>;
  onTrackOrder: (orderId: string) => Promise<void>;
  onCancelOrder: (orderId: string) => Promise<void>;
}

export default function OrderTrackingSection({
  orders,
  onRefreshAll,
  onTrackOrder,
  onCancelOrder,
}: OrderTrackingSectionProps) {
  const [autoRefresh, setAutoRefresh] = useState(true);

  const hasActiveOrder = orders.some(
    (o) => o.status !== "DELIVERED" && o.status !== "CANCELLED"
  );

  useEffect(() => {
    if (!autoRefresh || !hasActiveOrder) return;
    const interval = setInterval(() => {
      void onRefreshAll();
    }, 10000);
    return () => clearInterval(interval);
  }, [autoRefresh, hasActiveOrder, onRefreshAll]);

  return (
    <section
      aria-label="Order History and Simulated Tracking"
      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-bold text-ink-primary">
              Order History &amp; Simulated Tracking
            </h2>
            <span className="rounded-full bg-brand-light px-2.5 py-0.5 text-[11px] font-semibold text-brand-hover">
              Simulated
            </span>
          </div>
          <p className="mt-0.5 text-xs text-ink-secondary">
            Lifecycle: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED (cancellable in PLACED/ACCEPTED).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-200 bg-surface-bg px-3 py-1.5 text-xs font-medium text-ink-secondary">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="accent-brand-primary"
            />
            Auto-refresh {hasActiveOrder && autoRefresh ? "(10s)" : ""}
          </label>
          <button
            type="button"
            onClick={() => void onRefreshAll()}
            className="rounded-xl border border-slate-200 bg-white px-3.5 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand-primary hover:text-brand-primary transition"
          >
            Refresh All
          </button>
        </div>
      </div>

      {orders.length === 0 ? (
        <p className="mt-5 text-xs text-ink-secondary">
          No simulated orders placed yet. Place an order from your cart or Genie Chat to track it here.
        </p>
      ) : (
        <div className="mt-4 space-y-4">
          {orders.map((ord) => {
            const isCancelled = ord.status === "CANCELLED";
            const activeIndex = TIMELINE_STEPS.findIndex((s) => s.key === ord.status);

            return (
              <article
                key={ord.id}
                className="rounded-2xl border border-slate-200 bg-surface-bg/60 p-4 text-xs space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-bold text-ink-primary">
                        {ord.restaurant_name}
                      </span>
                      <span className="rounded bg-white px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-ink-secondary border border-slate-200">
                        Simulated Order
                      </span>
                    </div>
                    <p className="mt-0.5 truncate font-mono text-[11px] text-ink-secondary">
                      ID: {ord.id}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${
                        isCancelled
                          ? "bg-red-100 text-status-nonveg"
                          : ord.status === "DELIVERED"
                            ? "bg-emerald-100 text-status-veg"
                            : "bg-brand-light text-brand-hover"
                      }`}
                    >
                      {ord.status}
                    </span>
                    <button
                      type="button"
                      onClick={() => void onTrackOrder(ord.id)}
                      className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-semibold text-ink-primary hover:border-brand-primary transition"
                    >
                      Sync Status
                    </button>
                    {ord.can_cancel && (
                      <button
                        type="button"
                        onClick={() => void onCancelOrder(ord.id)}
                        className="rounded-lg border border-red-200 bg-white px-3 py-1.5 text-[11px] font-semibold text-status-nonveg hover:bg-red-50 transition"
                      >
                        Cancel Order
                      </button>
                    )}
                  </div>
                </div>

                {/* Visual 5-step timeline */}
                {isCancelled ? (
                  <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-status-nonveg">
                    Order cancelled{ord.cancellation_reason ? `: ${ord.cancellation_reason}` : "."}
                  </div>
                ) : (
                  <ol
                    aria-label="Simulated delivery timeline"
                    className="grid grid-cols-5 gap-1.5 rounded-xl border border-slate-200 bg-white p-3"
                  >
                    {TIMELINE_STEPS.map((step, idx) => {
                      const reached = activeIndex >= idx;
                      const current = activeIndex === idx;
                      return (
                        <li key={step.key} className="flex flex-col items-center text-center">
                          <div className="flex w-full items-center">
                            <span
                              className={`h-0.5 flex-1 ${
                                idx === 0
                                  ? "bg-transparent"
                                  : reached
                                    ? "bg-status-veg"
                                    : "bg-slate-200"
                              }`}
                            />
                            <span
                              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${
                                current
                                  ? "bg-brand-primary text-white ring-4 ring-brand-light"
                                  : reached
                                    ? "bg-status-veg text-white"
                                    : "bg-slate-200 text-ink-secondary"
                              }`}
                            >
                              {reached ? "✓" : idx + 1}
                            </span>
                            <span
                              className={`h-0.5 flex-1 ${
                                idx === TIMELINE_STEPS.length - 1
                                  ? "bg-transparent"
                                  : activeIndex > idx
                                    ? "bg-status-veg"
                                    : "bg-slate-200"
                              }`}
                            />
                          </div>
                          <span
                            className={`mt-1.5 text-[10px] leading-tight ${
                              current
                                ? "font-bold text-brand-primary"
                                : reached
                                  ? "font-semibold text-ink-primary"
                                  : "text-ink-secondary"
                            }`}
                          >
                            {step.label}
                          </span>
                        </li>
                      );
                    })}
                  </ol>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 text-ink-secondary">
                  <span>
                    Total: <strong className="text-ink-primary">₹{ord.total_amount}</strong> • Simulated ETA:{" "}
                    <strong className="text-ink-primary">{ord.eta_minutes} mins</strong>
                  </span>
                  <span className="truncate">Deliver to: {ord.delivery_address}</span>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {ord.items.map((item) => (
                    <span
                      key={item.id}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-ink-primary"
                    >
                      {item.dish_name_snapshot} × {item.quantity} (₹{item.line_total})
                    </span>
                  ))}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
