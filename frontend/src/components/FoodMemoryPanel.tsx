"use client";

import { useCallback, useEffect, useState } from "react";
import {
  FoodMemoryResponse,
  ReorderPreviewResponse,
  addComboToCart,
  fetchFoodMemory,
  previewReorder,
  removeFavorite,
  updateFoodPreferences,
} from "@/lib/api";
import { AlternativeCards } from "@/components/ComboAndGroupCards";

interface FoodMemoryPanelProps {
  open: boolean;
  onClose: () => void;
  onCartSync: () => Promise<void> | void;
  onAddSingleDish: (dishId: string) => Promise<void>;
}

const CUISINE_CHOICES = [
  "South Indian",
  "North Indian",
  "Chinese",
  "Italian",
  "Biryani",
  "Street Food",
  "Desserts",
  "Cafe",
  "Healthy",
];

export default function FoodMemoryPanel({
  open,
  onClose,
  onCartSync,
  onAddSingleDish,
}: FoodMemoryPanelProps) {
  const [memory, setMemory] = useState<FoodMemoryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [cuisines, setCuisines] = useState<string[]>([]);
  const [spice, setSpice] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [reorderPreview, setReorderPreview] = useState<ReorderPreviewResponse | null>(null);
  const [busyDishId, setBusyDishId] = useState<string | null>(null);
  const [reordering, setReordering] = useState(false);

  const loadMemory = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchFoodMemory();
      setMemory(data);
      setCuisines(data.preferences.favorite_cuisines || []);
      setSpice(
        data.preferences.preferred_spice_level !== null && data.preferences.preferred_spice_level !== undefined
          ? String(data.preferences.preferred_spice_level)
          : ""
      );
      setNotes(data.preferences.notes || "");
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open) {
      loadMemory();
    }
  }, [open, loadMemory]);

  if (!open) return null;

  const toggleCuisine = (c: string) => {
    setCuisines((prev) => (prev.includes(c) ? prev.filter((x) => x !== c) : [...prev, c]));
  };

  const handleSavePrefs = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSaveMsg(null);
    try {
      await updateFoodPreferences({
        favorite_cuisines: cuisines,
        preferred_spice_level: spice === "" ? null : Number(spice),
        recent_preferences: memory?.preferences.recent_preferences || [],
        notes: notes.trim() || null,
      });
      setSaveMsg("Saved preferences.");
      await loadMemory();
    } catch (err) {
      setSaveMsg(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setSaving(false);
    }
  };

  const handleRemoveFav = async (itemType: "dish" | "restaurant", itemId: string) => {
    await removeFavorite(itemType, itemId);
    await loadMemory();
  };

  const handlePreviewReorder = async (orderId: string) => {
    setReorderPreview(null);
    try {
      const prev = await previewReorder(orderId);
      setReorderPreview(prev);
    } catch {
      // ignore
    }
  };

  const handleConfirmReorderAdd = async () => {
    if (!reorderPreview || !reorderPreview.can_add_all) return;
    setReordering(true);
    try {
      await addComboToCart({
        items: reorderPreview.items.map((it) => ({ dish_id: it.dish_id, quantity: it.quantity })),
        replace_cart: true,
        client_request_id: `reorder_${reorderPreview.order_id}_${Date.now()}`,
      });
      await onCartSync();
      setReorderPreview(null);
      onClose();
    } finally {
      setReordering(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
      <div className="h-full w-full max-w-md overflow-y-auto bg-white p-5 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div>
            <h2 className="text-base font-bold text-ink-primary">Food Memory & Favourites</h2>
            <p className="text-xs text-ink-secondary">Saved preferences, favourites & safe reorders</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-ink-secondary hover:text-ink-primary"
          >
            Close
          </button>
        </div>

        {loading && !memory ? (
          <p className="mt-4 text-xs text-ink-secondary">Loading your food memory...</p>
        ) : (
          <div className="mt-4 space-y-5 text-xs">
            {/* Preferences Editor */}
            <form onSubmit={handleSavePrefs} className="rounded-xl border border-slate-200 p-3">
              <p className="font-bold text-ink-primary">Saved Cuisine & Spice Preferences</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {CUISINE_CHOICES.map((c) => {
                  const active = cuisines.includes(c);
                  return (
                    <button
                      key={c}
                      type="button"
                      onClick={() => toggleCuisine(c)}
                      className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
                        active
                          ? "bg-brand-primary text-white"
                          : "border border-slate-200 bg-slate-50 text-ink-secondary"
                      }`}
                    >
                      {c}
                    </button>
                  );
                })}
              </div>
              <div className="mt-3 grid grid-cols-2 gap-2">
                <label className="block">
                  <span className="font-semibold text-ink-secondary">Preferred Spice (0–5)</span>
                  <select
                    value={spice}
                    onChange={(e) => setSpice(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 px-2 py-1.5"
                  >
                    <option value="">No preference</option>
                    <option value="0">0 — No spice</option>
                    <option value="1">1 — Mild</option>
                    <option value="2">2 — Medium-mild</option>
                    <option value="3">3 — Medium</option>
                    <option value="4">4 — Spicy</option>
                    <option value="5">5 — Extra spicy</option>
                  </select>
                </label>
                <label className="block">
                  <span className="font-semibold text-ink-secondary">Note</span>
                  <input
                    type="text"
                    placeholder="e.g. Less oil"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 px-2 py-1.5"
                  />
                </label>
              </div>
              <div className="mt-2.5 flex items-center justify-between">
                <span className="text-[11px] text-emerald-700">{saveMsg}</span>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-brand-primary px-3 py-1.5 font-bold text-white hover:bg-brand-hover"
                >
                  {saving ? "Saving..." : "Save Preferences"}
                </button>
              </div>
            </form>

            {/* Saved Favourites */}
            <div>
              <p className="font-bold text-ink-primary">Saved Favourites ({memory?.favorites.length || 0})</p>
              {memory?.favorites.length ? (
                <div className="mt-2 space-y-1.5">
                  {memory.favorites.map((fav) => (
                    <div
                      key={`${fav.item_type}-${fav.item_id}`}
                      className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2"
                    >
                      <div>
                        <p className="font-semibold text-ink-primary">{fav.name}</p>
                        <p className="text-[11px] text-ink-secondary">
                          {fav.item_type === "dish" ? `Dish · ₹${fav.price}` : "Restaurant"} · {fav.subtitle}
                        </p>
                      </div>
                      <div className="flex items-center gap-1.5">
                        {fav.item_type === "dish" && (
                          <button
                            type="button"
                            onClick={async () => {
                              setBusyDishId(fav.item_id);
                              await onAddSingleDish(fav.item_id);
                              setBusyDishId(null);
                            }}
                            className="rounded-lg border border-brand-primary px-2 py-1 text-[11px] font-bold text-brand-primary"
                          >
                            {busyDishId === fav.item_id ? "..." : "+ ADD"}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleRemoveFav(fav.item_type, fav.item_id)}
                          className="rounded-lg border border-slate-200 px-2 py-1 text-[11px] text-red-600 hover:bg-red-50"
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-1 text-[11px] text-ink-secondary">
                  Tap the heart icon on any dish or restaurant to save it here.
                </p>
              )}
            </div>

            {/* Personalized Safe Picks */}
            {memory?.personalized_dishes.length ? (
              <div>
                <p className="font-bold text-ink-primary">Personalized Safe Picks</p>
                <AlternativeCards
                  items={memory.personalized_dishes}
                  busyDishId={busyDishId}
                  onAdd={async (dishId) => {
                    setBusyDishId(dishId);
                    await onAddSingleDish(dishId);
                    setBusyDishId(null);
                  }}
                />
              </div>
            ) : null}

            {/* Previous Orders & Reorder Revalidation */}
            <div>
              <p className="font-bold text-ink-primary">Recent Orders (Revalidate & Reorder)</p>
              {memory?.recent_orders.length ? (
                <div className="mt-2 space-y-2">
                  {memory.recent_orders.map((ord) => (
                    <div key={ord.order_id} className="rounded-xl border border-slate-200 p-2.5">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-ink-primary">{ord.restaurant_name}</span>
                        <span className="font-bold text-ink-primary">₹{ord.total_amount}</span>
                      </div>
                      <p className="text-[11px] text-ink-secondary">
                        {ord.items.map((i) => `${i.quantity}× ${i.dish_name}`).join(", ")}
                      </p>
                      <button
                        type="button"
                        onClick={() => handlePreviewReorder(ord.order_id)}
                        className="mt-1.5 rounded-lg border border-brand-primary px-2.5 py-1 text-[11px] font-bold text-brand-primary hover:bg-brand-light"
                      >
                        Check & Reorder
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-1 text-[11px] text-ink-secondary">No previous orders yet.</p>
              )}

              {reorderPreview && (
                <div className="mt-3 rounded-xl border border-brand-primary/40 bg-brand-light/40 p-3">
                  <p className="font-bold text-ink-primary">
                    Reorder Check: {reorderPreview.restaurant_name}
                  </p>
                  <p className="text-[11px] text-ink-secondary">
                    Previous: ₹{reorderPreview.old_total} → Current: ₹{reorderPreview.current_total}
                    {reorderPreview.price_changed ? " (price updated)" : ""}
                  </p>
                  {reorderPreview.blocking_reasons.length > 0 && (
                    <ul className="mt-1 list-disc pl-4 text-[11px] text-red-700">
                      {reorderPreview.blocking_reasons.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ul>
                  )}
                  <div className="mt-2 flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setReorderPreview(null)}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px]"
                    >
                      Dismiss
                    </button>
                    {reorderPreview.can_add_all && (
                      <button
                        type="button"
                        disabled={reordering}
                        onClick={handleConfirmReorderAdd}
                        className="rounded-lg bg-brand-primary px-3 py-1 text-[11px] font-bold text-white"
                      >
                        {reordering ? "Adding..." : `Add Reorder to Cart (₹${reorderPreview.current_total})`}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
