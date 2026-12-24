"use client";

import { CartState, OrderPreview } from "@/lib/api";

interface CartPanelProps {
  cart: CartState | null;
  orderPreview: OrderPreview | null;
  orderLoading: boolean;
  orderError?: string | null;
  onUpdateQty: (dishId: string, qty: number) => Promise<void>;
  onClearCart: () => Promise<void>;
  onPreviewOrder: () => Promise<void>;
  onCancelPreview: () => void;
  onAuthorizeHighValue: () => Promise<void>;
  onPlaceOrder: () => Promise<void>;
  onOpenAddressEditor?: () => void;
  onCloseDrawer?: () => void;
}

export default function CartPanel({
  cart,
  orderPreview,
  orderLoading,
  orderError,
  onUpdateQty,
  onClearCart,
  onPreviewOrder,
  onCancelPreview,
  onAuthorizeHighValue,
  onPlaceOrder,
  onOpenAddressEditor,
  onCloseDrawer,
}: CartPanelProps) {
  return (
    <div className="flex flex-col rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-bold text-ink-primary">Your Cart</h2>
          {cart && cart.total_items > 0 && (
            <span className="rounded-full bg-brand-light px-2 py-0.5 text-[11px] font-bold text-brand-primary">
              {cart.total_items} {cart.total_items === 1 ? "item" : "items"}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {cart && cart.items.length > 0 && (
            <button
              type="button"
              onClick={() => void onClearCart()}
              className="rounded-lg px-2 py-1 text-xs font-semibold text-status-nonveg hover:bg-red-50 transition"
            >
              Clear
            </button>
          )}
          {onCloseDrawer && (
            <button
              type="button"
              onClick={onCloseDrawer}
              aria-label="Close cart drawer"
              className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-ink-secondary hover:text-ink-primary"
            >
              Close
            </button>
          )}
        </div>
      </div>

      {!cart || cart.items.length === 0 ? (
        <div className="py-8 text-center space-y-2">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-light text-brand-primary">
            <svg viewBox="0 0 24 24" className="h-6 w-6" fill="none" aria-hidden="true">
              <path
                d="M6 6h15l-1.5 9h-12L6 6Zm0 0-.8-3H2M9 20a1 1 0 1 0 0-2 1 1 0 0 0 0 2Zm9 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <p className="text-sm font-semibold text-ink-primary">Your cart is empty</p>
          <p className="text-xs text-ink-secondary">
            Ask Genie or browse restaurants to add safety-verified dishes.
          </p>
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          {/* Restaurant Header */}
          <div className="rounded-xl bg-brand-light/70 border border-orange-100 px-3.5 py-2.5 text-xs">
            <div className="font-bold text-ink-primary">{cart.restaurant_name}</div>
            {cart.estimated_delivery_minutes !== null && (
              <div className="mt-0.5 text-ink-secondary">
                Simulated ETA: <strong className="text-ink-primary">{cart.estimated_delivery_minutes} mins</strong>
              </div>
            )}
          </div>

          {/* Warnings / Compatibility */}
          {cart.availability_warning && (
            <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-status-nonveg">
              {cart.availability_warning}
            </div>
          )}

          {cart.compatibility_errors && cart.compatibility_errors.length > 0 && (
            <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-status-nonveg space-y-1">
              <div className="font-semibold">Cart Compatibility Issues:</div>
              {cart.compatibility_errors.map((err, idx) => (
                <div key={idx}>
                  [{err.code}] {err.message}
                </div>
              ))}
            </div>
          )}

          {/* Items */}
          <ul className="divide-y divide-slate-100">
            {cart.items.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-2.5 py-2.5 text-xs">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-semibold text-ink-primary">{item.dish_name}</div>
                  <div className="mt-0.5 text-ink-secondary">
                    ₹{item.unit_price} × {item.quantity} ={" "}
                    <strong className="text-ink-primary">₹{item.line_total}</strong>
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={`Decrease quantity of ${item.dish_name}`}
                    onClick={() => void onUpdateQty(item.dish_id, item.quantity - 1)}
                    className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-sm font-bold text-ink-primary hover:border-brand-primary hover:text-brand-primary transition"
                  >
                    -
                  </button>
                  <span className="w-6 text-center font-bold text-ink-primary" aria-live="polite">
                    {item.quantity}
                  </span>
                  <button
                    type="button"
                    aria-label={`Increase quantity of ${item.dish_name}`}
                    onClick={() => void onUpdateQty(item.dish_id, item.quantity + 1)}
                    className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-sm font-bold text-brand-primary hover:border-brand-primary hover:bg-brand-light transition"
                  >
                    +
                  </button>
                </div>
              </li>
            ))}
          </ul>

          {/* Budget Summary */}
          <dl className="space-y-1.5 border-t border-slate-200 pt-3 text-xs">
            <div className="flex justify-between items-center">
              <dt className="text-ink-secondary">Item Total</dt>
              <dd className="text-base font-bold text-ink-primary">₹{cart.total_amount}</dd>
            </div>
            {cart.budget_limit !== null && (
              <div className="flex justify-between items-center">
                <dt className="text-ink-secondary">Remaining Budget (of ₹{cart.budget_limit})</dt>
                <dd
                  className={`font-semibold ${
                    (cart.remaining_budget ?? 0) >= 0 ? "text-status-veg" : "text-status-nonveg"
                  }`}
                >
                  {(cart.remaining_budget ?? 0) < 0
                    ? `-₹${Math.abs(cart.remaining_budget ?? 0)}`
                    : `₹${cart.remaining_budget}`}
                </dd>
              </div>
            )}
            {cart.requires_high_value_confirm && (
              <div className="rounded-lg bg-brand-light px-2.5 py-2 text-[11px] font-medium text-brand-hover border border-orange-200">
                Exceeds ₹2,000 — requires explicit browser authorization before placing order.
              </div>
            )}
          </dl>

          {/* Checkout Error Feedback (always visible inside CartPanel) */}
          {orderError && (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-status-nonveg space-y-2"
            >
              <p className="font-medium">{orderError}</p>
              {orderError.toLowerCase().includes("address") && onOpenAddressEditor && (
                <button
                  type="button"
                  onClick={() => {
                    onCloseDrawer?.();
                    onOpenAddressEditor();
                  }}
                  className="rounded-lg bg-brand-primary px-3 py-1.5 text-[11px] font-bold text-white hover:bg-brand-hover"
                >
                  Add Delivery Address
                </button>
              )}
            </div>
          )}

          {/* Checkout Preview Bound to Confirmation ID */}
          {!orderPreview ? (
            <button
              type="button"
              disabled={orderLoading}
              onClick={() => void onPreviewOrder()}
              className="w-full rounded-xl bg-brand-primary py-3 text-sm font-bold text-white shadow-sm transition hover:bg-brand-hover disabled:opacity-50"
            >
              {orderLoading ? "Preparing Preview..." : "Preview Simulated Checkout"}
            </button>
          ) : (
            <div className="rounded-xl border-2 border-brand-primary bg-brand-light/40 p-3.5 text-xs space-y-2.5 animate-fade-in">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-ink-primary">
                  Simulated Checkout Preview
                </span>
                <button
                  type="button"
                  onClick={onCancelPreview}
                  className="text-[11px] font-semibold text-ink-secondary hover:text-status-nonveg"
                >
                  Cancel
                </button>
              </div>
              <p className="text-[11px] text-ink-secondary">
                No real payment or delivery occurs. Token{" "}
                <code>{orderPreview.confirmation_id.slice(0, 8)}…</code> expires at{" "}
                {new Date(orderPreview.expires_at).toLocaleTimeString()}.
              </p>
              <div className="rounded-lg bg-white p-2.5 border border-orange-100 space-y-1">
                <div>
                  <span className="text-ink-secondary">Deliver to: </span>
                  <strong className="text-ink-primary">{orderPreview.delivery_address}</strong>
                </div>
                <div>
                  <span className="text-ink-secondary">Simulated ETA: </span>
                  <strong className="text-ink-primary">
                    {orderPreview.estimated_delivery_minutes} mins
                  </strong>
                </div>
                <div>
                  <span className="text-ink-secondary">Total: </span>
                  <strong className="text-sm text-brand-primary">₹{orderPreview.total_amount}</strong>
                </div>
              </div>

              {orderPreview.requires_high_value_confirm && !orderPreview.high_value_confirmed && (
                <div className="rounded-lg border border-red-200 bg-red-50 p-2.5 space-y-2">
                  <p className="font-semibold text-status-nonveg">
                    High-Value Order (&gt; ₹2,000): Explicit browser authorization required.
                  </p>
                  <button
                    type="button"
                    disabled={orderLoading}
                    onClick={() => void onAuthorizeHighValue()}
                    className="w-full rounded-lg bg-status-nonveg px-3 py-2 text-xs font-bold text-white hover:opacity-90 disabled:opacity-50"
                  >
                    Authorize High-Value Order (₹{orderPreview.total_amount})
                  </button>
                </div>
              )}

              <button
                type="button"
                disabled={
                  orderLoading ||
                  (orderPreview.requires_high_value_confirm && !orderPreview.high_value_confirmed)
                }
                onClick={() => void onPlaceOrder()}
                className="w-full rounded-xl bg-status-veg py-2.5 text-sm font-bold text-white shadow-sm transition hover:opacity-95 disabled:opacity-40"
              >
                {orderLoading ? "Placing Order..." : "Confirm & Place Simulated Order"}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
