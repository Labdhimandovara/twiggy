"use client";

import { useState } from "react";
import {
  AlternativeItemOut,
  ComboOption,
  ComboResponse,
  GroupMemberSpec,
  GroupPlanOption,
  GroupPlanResponse,
  planGroupMeal,
} from "@/lib/api";
import { DietBadge } from "@/components/DietBadge";

export function ComboCards({
  combo,
  onAddCombo,
  busyKey,
}: {
  combo: ComboResponse;
  onAddCombo: (items: Array<{ dish_id: string; quantity: number }>, key: string, replaceCart?: boolean) => Promise<void>;
  busyKey: string | null;
}) {
  if (!combo.feasible || combo.options.length === 0) {
    return (
      <div className="mt-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        <p className="font-semibold">No exact combo matched all constraints</p>
        {combo.impossible_reason && <p className="mt-1">{combo.impossible_reason}</p>}
        {combo.safe_alternatives.length > 0 && (
          <div className="mt-2 space-y-1">
            <p className="font-semibold text-amber-950">Safe alternatives:</p>
            {combo.safe_alternatives.map((alt, i) => (
              <div key={i} className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5">
                <div>
                  <span className="font-medium text-ink-primary">{alt.dish_name}</span>
                  <span className="ml-1 text-ink-secondary">· {alt.restaurant_name}</span>
                  <p className="text-[11px] text-ink-secondary">{alt.explanation}</p>
                </div>
                {alt.dish_id && (
                  <button
                    type="button"
                    disabled={busyKey !== null}
                    onClick={() => onAddCombo([{ dish_id: alt.dish_id!, quantity: 1 }], `alt-${alt.dish_id}`)}
                    className="rounded-lg border border-brand-primary px-2 py-1 text-[11px] font-bold text-brand-primary hover:bg-brand-light"
                  >
                    + ADD ₹{alt.price}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="mt-2.5 space-y-2.5">
      {combo.options.map((opt: ComboOption) => {
        const key = `${opt.label}-${opt.restaurant_id}`;
        return (
          <div key={key} className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="inline-block rounded-full bg-brand-light px-2 py-0.5 text-[10px] font-bold text-brand-primary">
                  {opt.label}
                </span>
                <p className="mt-1 text-xs font-bold text-ink-primary">
                  {opt.restaurant_name}{" "}
                  <span className="font-normal text-ink-secondary">· {opt.cuisine} · ~{opt.eta_minutes} mins</span>
                </p>
              </div>
              <div className="text-right">
                <p className="text-sm font-bold text-ink-primary">₹{opt.total_price}</p>
                {opt.remaining_budget !== null && (
                  <p className="text-[11px] text-emerald-700">₹{opt.remaining_budget} remaining</p>
                )}
              </div>
            </div>

            <ul className="mt-2 space-y-1 border-t border-slate-100 pt-2 text-xs">
              {opt.items.map((it) => (
                <li key={it.dish_id} className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <DietBadge vegType={it.veg_type} jain={it.jain_friendly} />
                    <span className="font-medium text-ink-primary">
                      {it.quantity} × {it.dish_name}
                    </span>
                    <span className="text-[10px] text-ink-secondary">({it.dish_id})</span>
                  </div>
                  <span className="font-semibold text-ink-primary">₹{it.line_total}</span>
                </li>
              ))}
            </ul>

            <p className="mt-2 text-[11px] text-ink-secondary">{opt.explanation}</p>
            <div className="mt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                disabled={busyKey !== null}
                onClick={() =>
                  onAddCombo(
                    opt.items.map((i) => ({ dish_id: i.dish_id, quantity: i.quantity })),
                    key
                  )
                }
                className="rounded-lg bg-brand-primary px-3 py-1.5 text-xs font-bold text-white hover:bg-brand-hover disabled:opacity-50"
              >
                {busyKey === key ? "Adding..." : "Add Combo"}
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function GroupPlanCards({
  groupPlan,
  onAddPlan,
  busyKey,
}: {
  groupPlan: GroupPlanResponse;
  onAddPlan: (items: Array<{ dish_id: string; quantity: number }>, key: string) => Promise<void>;
  busyKey: string | null;
}) {
  if (!groupPlan.feasible || groupPlan.plans.length === 0) {
    return (
      <div className="mt-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        <p className="font-semibold">Group plan could not be satisfied</p>
        {groupPlan.impossible_reason && <p className="mt-1">{groupPlan.impossible_reason}</p>}
      </div>
    );
  }

  return (
    <div className="mt-2.5 space-y-2.5">
      {groupPlan.plans.map((plan: GroupPlanOption, idx: number) => {
        const key = `group-${plan.restaurant_id}-${idx}`;
        return (
          <div key={key} className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="inline-block rounded-full bg-brand-light px-2 py-0.5 text-[10px] font-bold text-brand-primary">
                  {plan.label}
                </span>
                <p className="mt-1 text-xs font-bold text-ink-primary">
                  {plan.restaurant_name} · ~{plan.eta_minutes} mins
                </p>
              </div>
              <div className="text-right">
                <p className="text-sm font-bold text-ink-primary">Group Total: ₹{plan.total_price}</p>
                {plan.remaining_budget !== null && (
                  <p className="text-[11px] text-emerald-700">₹{plan.remaining_budget} remaining</p>
                )}
              </div>
            </div>

            <div className="mt-2 space-y-1.5 border-t border-slate-100 pt-2 text-xs">
              {plan.member_selections.map((ms, mIdx) => (
                <div key={mIdx} className="rounded-lg bg-slate-50 px-2.5 py-1.5">
                  <div className="flex items-center justify-between font-semibold text-ink-primary">
                    <span>
                      {ms.member_name} ({ms.effective_diet})
                    </span>
                    <span>₹{ms.member_total}</span>
                  </div>
                  {ms.items.map((it) => (
                    <p key={it.dish_id} className="text-[11px] text-ink-secondary">
                      {it.quantity} × {it.dish_name} (₹{it.line_total})
                    </p>
                  ))}
                </div>
              ))}
              {plan.shared_items.length > 0 && (
                <div className="rounded-lg bg-brand-light/40 px-2.5 py-1.5">
                  <p className="font-semibold text-ink-primary">Shared Items</p>
                  {plan.shared_items.map((sit) => (
                    <p key={sit.dish_id} className="text-[11px] text-ink-secondary">
                      {sit.quantity} × {sit.dish_name} — ₹{sit.line_total}
                    </p>
                  ))}
                </div>
              )}
            </div>

            <p className="mt-2 text-[10px] text-ink-secondary">{plan.compatibility_note}</p>
            <p className="mt-0.5 text-[10px] text-amber-700">{plan.cross_contamination_note}</p>
            <div className="mt-2 flex justify-end">
              <button
                type="button"
                disabled={busyKey !== null}
                onClick={() => onAddPlan(plan.all_items, key)}
                className="rounded-lg bg-brand-primary px-3 py-1.5 text-xs font-bold text-white hover:bg-brand-hover disabled:opacity-50"
              >
                {busyKey === key ? "Adding..." : "Add Group Plan"}
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function GroupPlannerModal({
  open,
  onClose,
  onPlanGenerated,
}: {
  open: boolean;
  onClose: () => void;
  onPlanGenerated: (res: GroupPlanResponse) => void;
}) {
  const [peopleCount, setPeopleCount] = useState(4);
  const [totalBudget, setTotalBudget] = useState("1200");
  const [cuisine, setCuisine] = useState("");
  const [members, setMembers] = useState<GroupMemberSpec[]>([
    { name: "Person 1", diet: "jain", allergens: [] },
    { name: "Person 2", diet: "jain", allergens: [] },
    { name: "Person 3", diet: "veg", allergens: ["peanut"] },
    { name: "Person 4", diet: "veg", allergens: [] },
  ]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (!open) return null;

  const syncCount = (next: number) => {
    const clamped = Math.max(1, Math.min(8, next));
    setPeopleCount(clamped);
    setMembers((prev) => {
      const copy = [...prev];
      while (copy.length < clamped) {
        copy.push({ name: `Person ${copy.length + 1}`, diet: "veg", allergens: [] });
      }
      return copy.slice(0, clamped);
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setErr(null);
    try {
      const res = await planGroupMeal({
        people_count: peopleCount,
        members,
        total_budget: totalBudget ? Number(totalBudget) : null,
        cuisine: cuisine.trim() || null,
        include_shared_items: true,
      });
      onPlanGenerated(res);
      onClose();
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Failed to plan group meal");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-bold text-ink-primary">AI Group Meal Planner</h3>
          <button type="button" onClick={onClose} className="text-sm text-ink-secondary hover:text-ink-primary">
            Close
          </button>
        </div>
        <form onSubmit={handleSubmit} className="mt-3 space-y-3 text-xs">
          <div className="grid grid-cols-3 gap-2">
            <label className="block">
              <span className="font-semibold text-ink-secondary">People</span>
              <input
                type="number"
                min={1}
                max={8}
                value={peopleCount}
                onChange={(e) => syncCount(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-ink-secondary">Total Budget (₹)</span>
              <input
                type="number"
                min={100}
                value={totalBudget}
                onChange={(e) => setTotalBudget(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="font-semibold text-ink-secondary">Cuisine (opt.)</span>
              <input
                type="text"
                placeholder="e.g. North Indian"
                value={cuisine}
                onChange={(e) => setCuisine(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5"
              />
            </label>
          </div>

          <div className="space-y-2">
            {members.map((m, idx) => (
              <div key={idx} className="grid grid-cols-3 gap-2 rounded-lg border border-slate-100 bg-slate-50 p-2">
                <input
                  type="text"
                  value={m.name}
                  onChange={(e) =>
                    setMembers((prev) => prev.map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)))
                  }
                  className="rounded border border-slate-200 bg-white px-2 py-1"
                />
                <select
                  value={m.diet || "veg"}
                  onChange={(e) =>
                    setMembers((prev) => prev.map((x, i) => (i === idx ? { ...x, diet: e.target.value } : x)))
                  }
                  className="rounded border border-slate-200 bg-white px-2 py-1"
                >
                  <option value="jain">Jain</option>
                  <option value="veg">Veg</option>
                  <option value="eggetarian">Eggetarian</option>
                  <option value="nonveg">Non-Veg</option>
                </select>
                <input
                  type="text"
                  placeholder="Allergens (e.g. peanut)"
                  value={m.allergens.join(", ")}
                  onChange={(e) =>
                    setMembers((prev) =>
                      prev.map((x, i) =>
                        i === idx
                          ? { ...x, allergens: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) }
                          : x
                      )
                    )
                  }
                  className="rounded border border-slate-200 bg-white px-2 py-1"
                />
              </div>
            ))}
          </div>

          {err && <p className="text-red-600">{err}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={onClose} className="rounded-lg border border-slate-200 px-3 py-1.5">
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="rounded-lg bg-brand-primary px-4 py-1.5 font-bold text-white hover:bg-brand-hover disabled:opacity-50"
            >
              {loading ? "Planning..." : "Generate Group Plan"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export function AlternativeCards({
  items,
  onAdd,
  busyDishId,
}: {
  items: AlternativeItemOut[];
  onAdd: (dishId: string) => Promise<void>;
  busyDishId: string | null;
}) {
  if (!items.length) return null;
  return (
    <div className="mt-2 grid gap-2 sm:grid-cols-2">
      {items.map((alt) => (
        <div key={alt.dish_id} className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-2.5 text-xs">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <DietBadge vegType={alt.veg_type} jain={alt.jain_friendly} />
              <p className="truncate font-semibold text-ink-primary">{alt.dish_name}</p>
            </div>
            <p className="truncate text-[11px] text-ink-secondary">
              {alt.restaurant_name} · ~{alt.eta_minutes} mins
            </p>
            <p className="mt-0.5 text-[11px] text-emerald-700">{alt.suitability_reason}</p>
          </div>
          <button
            type="button"
            disabled={busyDishId !== null}
            onClick={() => onAdd(alt.dish_id)}
            className="shrink-0 rounded-lg border border-brand-primary px-2.5 py-1 text-[11px] font-bold text-brand-primary hover:bg-brand-light"
          >
            {busyDishId === alt.dish_id ? "..." : `ADD ₹${alt.price}`}
          </button>
        </div>
      ))}
    </div>
  );
}
