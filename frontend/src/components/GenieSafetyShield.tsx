"use client";

import { useState } from "react";
import { CartState, MenuResponse, OrderPreview, RestaurantSearchResponse, UserProfile } from "@/lib/api";

type CheckStatus = "verified" | "pending" | "blocked";

interface ShieldItem {
  label: string;
  status: CheckStatus;
  detail: string;
}

interface GenieSafetyShieldProps {
  user: UserProfile;
  cart: CartState | null;
  searchResults: RestaurantSearchResponse | null;
  selectedMenu: MenuResponse | null;
  orderPreview: OrderPreview | null;
  confirmationState?: string;
}

export default function GenieSafetyShield({
  user,
  cart,
  searchResults,
  selectedMenu,
  orderPreview,
  confirmationState,
}: GenieSafetyShieldProps) {
  const [expanded, setExpanded] = useState(false);

  const compatErrors = cart?.compatibility_errors || [];
  const hasDietError = compatErrors.some((e) =>
    String(e.code || "").toUpperCase().includes("DIET")
  );
  const hasAllergenError =
    user.has_unsupported_allergens ||
    compatErrors.some((e) => String(e.code || "").toUpperCase().includes("ALLERGEN"));

  const dietStatus: CheckStatus = hasDietError
    ? "blocked"
    : (cart && cart.items.length > 0) || orderPreview || searchResults || selectedMenu
      ? "verified"
      : "pending";
  const dietDetail = hasDietError
    ? compatErrors.find((e) => String(e.code || "").toUpperCase().includes("DIET"))?.message ||
      "Cart contains items incompatible with your diet."
    : `Filtered for ${user.diet} preference`;

  const allergenStatus: CheckStatus = hasAllergenError
    ? "blocked"
    : (cart && cart.items.length > 0) || orderPreview || searchResults || selectedMenu
      ? "verified"
      : "pending";
  const allergenDetail = user.has_unsupported_allergens
    ? `Unsupported allergen(s): ${user.unsupported_allergens.join(", ")} (blocked for safety)`
    : hasAllergenError
      ? compatErrors.find((e) => String(e.code || "").toUpperCase().includes("ALLERGEN"))?.message ||
        "Allergen conflict detected."
      : user.allergens.length > 0
        ? `Excluding ${user.allergens.join(", ")}`
        : "No allergens declared";

  const effectiveBudget = orderPreview?.effective_budget ?? cart?.budget_limit ?? user.default_budget;
  const remainingBudget = orderPreview?.remaining_budget ?? cart?.remaining_budget ?? null;
  const isOverBudget = remainingBudget !== null && remainingBudget < 0;
  const budgetStatus: CheckStatus = isOverBudget
    ? "blocked"
    : effectiveBudget === null
      ? "pending"
      : cart && cart.items.length > 0
        ? "verified"
        : "pending";
  const budgetDetail =
    effectiveBudget === null
      ? "No budget limit set"
      : isOverBudget
        ? `Over ₹${effectiveBudget} budget by ₹${Math.abs(remainingBudget!)}`
        : cart && cart.items.length > 0
          ? `₹${cart.total_amount} within ₹${effectiveBudget} limit`
          : `Limit ₹${effectiveBudget}`;

  const availBlocked =
    Boolean(cart?.availability_warning) ||
    cart?.restaurant_is_open === false ||
    selectedMenu?.is_open === false;
  const availVerified =
    !availBlocked &&
    ((cart && cart.items.length > 0 && cart.restaurant_is_open === true) ||
      selectedMenu?.is_open === true ||
      Boolean(orderPreview));
  const availStatus: CheckStatus = availBlocked
    ? "blocked"
    : availVerified
      ? "verified"
      : "pending";
  const availDetail = cart?.availability_warning
    ? cart.availability_warning
    : cart?.restaurant_is_open === false || selectedMenu?.is_open === false
      ? "Restaurant is currently closed"
      : cart?.restaurant_name
        ? `${cart.restaurant_name} is open`
        : selectedMenu
          ? `${selectedMenu.restaurant_name} is open`
          : "Checked when you browse or add items";

  const etaMinutes =
    orderPreview?.estimated_delivery_minutes ?? cart?.estimated_delivery_minutes ?? null;
  const etaStatus: CheckStatus = etaMinutes !== null ? "verified" : "pending";
  const etaDetail =
    etaMinutes !== null ? `Estimated ${etaMinutes} mins` : "Calculated once dishes are added";

  const needsHighValue =
    Boolean(orderPreview?.requires_high_value_confirm && !orderPreview?.high_value_confirmed);
  const confirmStatus: CheckStatus = needsHighValue
    ? "blocked"
    : orderPreview && orderPreview.validation_status === "VALID"
      ? "verified"
      : confirmationState === "ORDER_PLACED"
        ? "verified"
        : "pending";
  const confirmDetail = needsHighValue
    ? "Orders over ₹2,000 need your explicit approval"
    : orderPreview
      ? "Preview verified and ready to place"
      : confirmationState === "ORDER_PLACED"
        ? "Order confirmed"
        : "Confirmed at checkout";

  const items: ShieldItem[] = [
    { label: "Diet", status: dietStatus, detail: dietDetail },
    { label: "Allergens", status: allergenStatus, detail: allergenDetail },
    { label: "Budget", status: budgetStatus, detail: budgetDetail },
    { label: "Availability", status: availStatus, detail: availDetail },
    { label: "Delivery ETA", status: etaStatus, detail: etaDetail },
    { label: "Confirmation", status: confirmStatus, detail: confirmDetail },
  ];

  const hasBlocked = items.some((i) => i.status === "blocked");
  const disclaimer =
    selectedMenu?.allergen_disclaimer ||
    searchResults?.allergen_disclaimer ||
    "Allergen checks use declared menu tags and cannot guarantee absence of kitchen cross-contamination.";

  return (
    <section
      aria-label="Safety checks"
      className={`rounded-2xl border bg-white px-4 py-3.5 shadow-sm ${
        hasBlocked ? "border-red-200" : "border-slate-200"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold text-ink-primary">Safety Shield:</span>
          {items.map((item) => (
            <span
              key={item.label}
              title={item.detail}
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium border ${
                item.status === "verified"
                  ? "border-emerald-200 bg-emerald-50 text-status-veg"
                  : item.status === "blocked"
                    ? "border-red-200 bg-red-50 text-status-nonveg"
                    : "border-slate-200 bg-surface-bg text-ink-secondary"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  item.status === "verified"
                    ? "bg-status-veg"
                    : item.status === "blocked"
                      ? "bg-status-nonveg"
                      : "bg-slate-400"
                }`}
              />
              {item.label}
            </span>
          ))}
        </div>

        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="text-xs font-semibold text-brand-primary hover:underline"
        >
          {expanded ? "Hide details" : "Details"}
        </button>
      </div>

      {expanded && (
        <div className="mt-3 grid gap-2 border-t border-slate-100 pt-3 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((item) => (
            <div key={item.label} className="rounded-xl bg-surface-bg px-3 py-2 text-xs">
              <div className="flex items-center justify-between font-semibold text-ink-primary">
                <span>{item.label}</span>
                <span
                  className={
                    item.status === "verified"
                      ? "text-status-veg"
                      : item.status === "blocked"
                        ? "text-status-nonveg"
                        : "text-ink-secondary"
                  }
                >
                  {item.status === "verified"
                    ? "Verified"
                    : item.status === "blocked"
                      ? "Action needed"
                      : "Pending"}
                </span>
              </div>
              <p className="mt-0.5 text-[11px] text-ink-secondary">{item.detail}</p>
            </div>
          ))}
        </div>
      )}

      <p className="mt-2 text-[11px] text-ink-secondary">{disclaimer}</p>
    </section>
  );
}
