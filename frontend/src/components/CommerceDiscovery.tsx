"use client";

import { FormEvent } from "react";
import { CartState, MenuResponse, RestaurantSearchResponse } from "@/lib/api";
import { DietBadge, FoodPhoto, SpiceIndicator } from "@/components/DietBadge";
import { getCuisineImage, getDishImage } from "@/lib/foodImages";

const CUISINE_CHIPS = [
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Healthy",
  "Desserts",
  "Seafood",
] as const;

interface CommerceDiscoveryProps {
  city: string;
  userDiet: string;
  cart: CartState | null;
  searchQuery: string;
  setSearchQuery: (v: string) => void;
  searchCuisine: string;
  setSearchCuisine: (v: string) => void;
  searchMaxPrice: string;
  setSearchMaxPrice: (v: string) => void;
  searchMaxEta: string;
  setSearchMaxEta: (v: string) => void;
  searchResults: RestaurantSearchResponse | null;
  selectedMenu: MenuResponse | null;
  setSelectedMenu: (m: MenuResponse | null) => void;
  commerceError: string | null;
  commerceLoading: boolean;
  onSearch: (e?: FormEvent, overrideCuisine?: string) => Promise<void>;
  onSelectRestaurant: (restaurantId: string) => Promise<void>;
  onAddToCart: (dishId: string) => Promise<void>;
  onUpdateQty: (dishId: string, qty: number) => Promise<void>;
  favoriteDishIds?: Set<string>;
  onToggleFavoriteDish?: (dishId: string) => Promise<void>;
}

export default function CommerceDiscovery({
  city,
  userDiet,
  cart,
  searchQuery,
  setSearchQuery,
  searchCuisine,
  setSearchCuisine,
  searchMaxPrice,
  setSearchMaxPrice,
  searchMaxEta,
  setSearchMaxEta,
  searchResults,
  selectedMenu,
  setSelectedMenu,
  commerceError,
  commerceLoading,
  onSearch,
  onSelectRestaurant,
  onAddToCart,
  onUpdateQty,
  favoriteDishIds,
  onToggleFavoriteDish,
}: CommerceDiscoveryProps) {
  const getDishQty = (dishId: string): number => {
    const item = cart?.items.find((i) => i.dish_id === dishId);
    return item ? item.quantity : 0;
  };

  const visibleCuisines =
    userDiet === "veg" || userDiet === "jain"
      ? CUISINE_CHIPS.filter((c) => c !== "Seafood")
      : CUISINE_CHIPS;

  return (
    <section
      aria-label="Explore Restaurants and Menus"
      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-4">
        <div>
          <h2 className="text-lg font-bold text-ink-primary">
            Restaurants in {city}
          </h2>
          <p className="text-xs text-ink-secondary">
            Showing {userDiet} dishes safe for your profile
          </p>
        </div>
      </div>

      {/* Quick Cuisine Categories with Food Photos */}
      <div className="flex gap-2.5 overflow-x-auto pb-3 thin-scrollbar">
        {visibleCuisines.map((c) => {
          const img = getCuisineImage(c, userDiet);
          const active = searchCuisine.toLowerCase() === c.toLowerCase();
          return (
            <button
              key={c}
              type="button"
              onClick={() => {
                const next = active ? "" : c;
                setSearchCuisine(next);
                void onSearch(undefined, next);
              }}
              className={`flex shrink-0 items-center gap-2 rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition ${
                active
                  ? "border-brand-primary bg-brand-light text-brand-primary"
                  : "border-slate-200 bg-surface-bg text-ink-primary hover:border-brand-primary/50"
              }`}
            >
              <FoodPhoto src={img.src} alt={img.alt} className="h-7 w-7 rounded-lg" />
              <span>{c}</span>
            </button>
          );
        })}
      </div>

      {commerceError && (
        <div
          role="alert"
          className="mt-3 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-status-nonveg"
        >
          {commerceError}
        </div>
      )}

      <form onSubmit={(e) => void onSearch(e)} className="mt-3 grid gap-2.5 sm:grid-cols-6">
        <input
          type="text"
          aria-label="Search dish or restaurant"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search for dishes or restaurants..."
          className="sm:col-span-2 rounded-xl border border-slate-200 bg-surface-bg px-3.5 py-2.5 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
        />
        <input
          type="text"
          aria-label="Filter by cuisine"
          value={searchCuisine}
          onChange={(e) => setSearchCuisine(e.target.value)}
          placeholder="Cuisine"
          className="rounded-xl border border-slate-200 bg-surface-bg px-3 py-2.5 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
        />
        <input
          type="number"
          aria-label="Max price in rupees"
          min={1}
          value={searchMaxPrice}
          onChange={(e) => setSearchMaxPrice(e.target.value)}
          placeholder="Max ₹"
          className="rounded-xl border border-slate-200 bg-surface-bg px-3 py-2.5 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
        />
        <input
          type="number"
          aria-label="Max delivery time in minutes"
          min={5}
          value={searchMaxEta}
          onChange={(e) => setSearchMaxEta(e.target.value)}
          placeholder="Max mins"
          className="rounded-xl border border-slate-200 bg-surface-bg px-3 py-2.5 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
        />
        <button
          type="submit"
          disabled={commerceLoading}
          className="rounded-xl bg-brand-primary px-4 py-2.5 text-xs font-bold text-white hover:bg-brand-hover disabled:opacity-50 transition"
        >
          {commerceLoading ? "Searching..." : "Search"}
        </button>
      </form>

      {selectedMenu ? (
        <div className="mt-6 animate-fade-in">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-brand-light/70 border border-orange-100 p-4">
            <div className="flex items-center gap-3.5 min-w-0">
              <FoodPhoto
                src={getCuisineImage(selectedMenu.cuisine, userDiet).src}
                alt={`${selectedMenu.restaurant_name} representative photo`}
                className="h-16 w-16"
                showLabel
              />
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-base font-bold text-ink-primary truncate">
                    {selectedMenu.restaurant_name}
                  </h3>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      selectedMenu.is_open
                        ? "bg-emerald-50 text-status-veg border border-emerald-200"
                        : "bg-red-50 text-status-nonveg border border-red-200"
                    }`}
                  >
                    {selectedMenu.is_open ? "Open" : "Closed"}
                  </span>
                </div>
                <p className="mt-1 text-xs text-ink-secondary">
                  {selectedMenu.cuisine} • ★ {selectedMenu.rating} • {selectedMenu.distance_km} km •{" "}
                  {selectedMenu.total} dishes
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setSelectedMenu(null)}
              className="rounded-xl border border-brand-primary bg-white px-3.5 py-2 text-xs font-bold text-brand-primary hover:bg-brand-light transition"
            >
              ← All Restaurants
            </button>
          </div>

          {selectedMenu.dishes.length === 0 ? (
            <p className="mt-5 text-xs text-ink-secondary">
              No dishes match your dietary and allergen preferences here.
            </p>
          ) : (
            <div className="mt-4 grid gap-3.5 sm:grid-cols-2">
              {selectedMenu.dishes.map((dish) => {
                const qty = getDishQty(dish.id);
                const photo = getDishImage({
                  name: dish.name,
                  vegType: dish.veg_type,
                  jainFriendly: dish.jain_friendly,
                  category: dish.category,
                  cuisine: selectedMenu.cuisine,
                });

                return (
                  <article
                    key={dish.id}
                    className="flex gap-3.5 rounded-2xl border border-slate-200 bg-white p-3.5 hover:border-brand-primary/50 hover:shadow-sm transition"
                  >
                    <FoodPhoto
                      src={photo.src}
                      alt={photo.alt}
                      className="h-24 w-24 sm:h-28 sm:w-28"
                      showLabel
                    />

                    <div className="flex min-w-0 flex-1 flex-col justify-between">
                      <div>
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <DietBadge vegType={dish.veg_type} jain={dish.jain_friendly} />
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            {onToggleFavoriteDish && (
                              <button
                                type="button"
                                aria-label={
                                  favoriteDishIds?.has(dish.id)
                                    ? `Remove ${dish.name} from favourites`
                                    : `Save ${dish.name} to favourites`
                                }
                                onClick={() => void onToggleFavoriteDish(dish.id)}
                                className={`text-sm leading-none ${
                                  favoriteDishIds?.has(dish.id)
                                    ? "text-red-500"
                                    : "text-slate-300 hover:text-red-400"
                                }`}
                              >
                                ♥
                              </button>
                            )}
                            <span className="text-xs font-semibold text-status-veg">
                              ★ {dish.rating}
                            </span>
                          </div>
                        </div>

                        <h4 className="mt-1 text-sm font-bold text-ink-primary leading-snug line-clamp-2">
                          {dish.name}
                        </h4>

                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-ink-secondary">
                          <span>{dish.eta_minutes} mins</span>
                          <span>•</span>
                          <SpiceIndicator level={dish.spice_level} />
                        </div>

                        {dish.allergens.length > 0 && (
                          <p className="mt-1 text-[11px] text-ink-secondary truncate">
                            Contains: {dish.allergens.join(", ")}
                          </p>
                        )}
                      </div>

                      <div className="mt-2.5 flex items-center justify-between gap-2">
                        <span className="text-sm font-extrabold text-ink-primary">
                          ₹{dish.price}
                        </span>

                        {qty > 0 ? (
                          <div className="inline-flex items-center gap-1 rounded-xl border border-brand-primary bg-brand-light px-1.5 py-1">
                            <button
                              type="button"
                              aria-label={`Decrease quantity of ${dish.name}`}
                              onClick={() => void onUpdateQty(dish.id, qty - 1)}
                              className="flex h-6 w-6 items-center justify-center rounded-lg bg-white text-xs font-bold text-brand-primary hover:bg-orange-50"
                            >
                              -
                            </button>
                            <span className="w-5 text-center text-xs font-bold text-brand-primary">
                              {qty}
                            </span>
                            <button
                              type="button"
                              aria-label={`Increase quantity of ${dish.name}`}
                              onClick={() => void onUpdateQty(dish.id, qty + 1)}
                              className="flex h-6 w-6 items-center justify-center rounded-lg bg-brand-primary text-xs font-bold text-white hover:bg-brand-hover"
                            >
                              +
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => void onAddToCart(dish.id)}
                            className="rounded-xl border border-brand-primary bg-white px-4 py-1.5 text-xs font-bold text-brand-primary hover:bg-brand-primary hover:text-white transition"
                          >
                            ADD
                          </button>
                        )}
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      ) : searchResults ? (
        <div className="mt-6 animate-fade-in">
          <p className="mb-3 text-xs text-ink-secondary">
            <strong className="text-ink-primary">{searchResults.total}</strong> open restaurants in{" "}
            <strong className="text-ink-primary">{searchResults.city}</strong>
          </p>
          {searchResults.restaurants.length === 0 ? (
            <div className="rounded-2xl border border-slate-200 bg-surface-bg p-5 text-xs text-ink-secondary">
              No open restaurants match your current filters.
            </div>
          ) : (
            <div className="grid gap-3.5 sm:grid-cols-2">
              {searchResults.restaurants.map((rest) => {
                const photo = getCuisineImage(rest.cuisine, userDiet);
                return (
                  <article
                    key={rest.id}
                    className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white overflow-hidden hover:border-brand-primary/60 hover:shadow-sm transition"
                  >
                    <div className="flex gap-3.5 p-3.5">
                      <FoodPhoto
                        src={photo.src}
                        alt={photo.alt}
                        className="h-24 w-24"
                        showLabel
                      />
                      <div className="min-w-0 flex-1 flex flex-col justify-between">
                        <div>
                          <div className="flex items-start justify-between gap-2">
                            <h3 className="text-sm font-bold text-ink-primary leading-snug">
                              {rest.name}
                            </h3>
                            <span className="shrink-0 rounded-lg bg-emerald-50 px-2 py-0.5 text-[11px] font-bold text-status-veg border border-emerald-200">
                              ★ {rest.rating}
                            </span>
                          </div>
                          <p className="mt-1 text-xs text-ink-secondary">
                            {rest.cuisine} • {rest.estimated_delivery_minutes} mins •{" "}
                            {rest.distance_km} km
                          </p>
                        </div>
                        <p className="mt-2 text-xs text-ink-secondary">
                          {rest.matching_dish_count} dishes from ₹{rest.min_dish_price}
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void onSelectRestaurant(rest.id)}
                      className="w-full border-t border-slate-100 bg-surface-bg/60 py-2.5 text-xs font-bold text-brand-primary hover:bg-brand-light transition"
                    >
                      View Menu
                    </button>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        <div className="mt-5 rounded-2xl border border-dashed border-slate-200 bg-surface-bg/70 p-5 text-center text-xs text-ink-secondary">
          Tap a cuisine above or click <strong className="text-ink-primary">Search</strong> to explore restaurants in{" "}
          <strong className="text-ink-primary">{city}</strong>.
        </div>
      )}
    </section>
  );
}
