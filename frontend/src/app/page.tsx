"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import GenieChat from "@/components/GenieChat";
import {
  CANONICAL_ALLERGENS,
  CartState,
  HealthResponse,
  MenuResponse,
  OrderOut,
  OrderPreview,
  RestaurantSearchResponse,
  SUPPORTED_CITIES,
  SUPPORTED_DIETS,
  UserProfile,
  addAddress,
  addToCart,
  authorizeHighValueOrder,
  cancelOrder,
  clearCart,
  fetchCart,
  fetchHealth,
  fetchMe,
  fetchMenu,
  fetchOrders,
  login,
  logout,
  placeOrder,
  previewOrder,
  removeCartItem,
  searchRestaurants,
  signup,
  trackOrder,
  updateCartItem,
  updateProfile,
} from "@/lib/api";

type ConnectionState = "checking" | "connected" | "disconnected";
type AuthMode = "login" | "signup";

function DietBadge({ vegType, jain }: { vegType: string; jain: boolean }) {
  const isVeg = vegType === "veg";
  const colorClass = isVeg ? "border-status-veg text-status-veg" : "border-status-nonveg text-status-nonveg";
  const dotClass = isVeg ? "bg-status-veg" : "bg-status-nonveg";
  return (
    <span className="inline-flex items-center gap-1.5 text-[11px] font-medium">
      <span className={`inline-flex h-3.5 w-3.5 items-center justify-center rounded-sm border ${colorClass}`}>
        <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
      </span>
      <span className={isVeg ? "text-status-veg" : "text-status-nonveg"}>
        {vegType}
      </span>
      {jain && (
        <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-status-veg border border-emerald-200">
          Jain
        </span>
      )}
    </span>
  );
}

export default function HomePage() {
  const [connState, setConnState] = useState<ConnectionState>("checking");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [connError, setConnError] = useState<string | null>(null);

  const [user, setUser] = useState<UserProfile | null>(null);
  const [authLoading, setAuthLoading] = useState<boolean>(true);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);

  // Auth & Profile form fields
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [city, setCity] = useState<string>(SUPPORTED_CITIES[0]);
  const [diet, setDiet] = useState<string>("veg");
  const [selectedAllergens, setSelectedAllergens] = useState<string[]>([]);
  const [extraAllergens, setExtraAllergens] = useState("");
  const [budget, setBudget] = useState("");
  const [addressLine, setAddressLine] = useState("");
  const [newAddrLabel, setNewAddrLabel] = useState("Work");
  const [newAddrLine, setNewAddrLine] = useState("");

  // Phase 2 Commerce Verification state
  const [searchQuery, setSearchQuery] = useState("");
  const [searchCuisine, setSearchCuisine] = useState("");
  const [searchMaxPrice, setSearchMaxPrice] = useState("");
  const [searchMaxEta, setSearchMaxEta] = useState("");
  const [searchResults, setSearchResults] = useState<RestaurantSearchResponse | null>(null);
  const [selectedMenu, setSelectedMenu] = useState<MenuResponse | null>(null);
  const [cart, setCart] = useState<CartState | null>(null);
  const [commerceError, setCommerceError] = useState<string | null>(null);
  const [commerceLoading, setCommerceLoading] = useState<boolean>(false);

  // Phase 3 Order Preview, Confirmation & History state
  const [orderPreview, setOrderPreview] = useState<OrderPreview | null>(null);
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [orderSuccess, setOrderSuccess] = useState<OrderOut | null>(null);
  const [orderLoading, setOrderLoading] = useState<boolean>(false);

  const checkBackend = useCallback(async () => {
    setConnState("checking");
    setConnError(null);
    try {
      const data = await fetchHealth();
      setHealth(data);
      setConnState("connected");
    } catch (err) {
      setHealth(null);
      setConnState("disconnected");
      setConnError(err instanceof Error ? err.message : "Unable to reach backend");
    }
  }, []);

  const loadCart = useCallback(async () => {
    try {
      const data = await fetchCart();
      setCart(data);
    } catch {
      setCart(null);
    }
  }, []);

  const loadOrders = useCallback(async () => {
    try {
      const data = await fetchOrders();
      setOrders(data);
    } catch {
      setOrders([]);
    }
  }, []);

  const syncUserFields = useCallback((profile: UserProfile) => {
    setUser(profile);
    setName(profile.name);
    setCity(profile.city);
    setDiet(profile.diet);
    setSelectedAllergens(profile.allergens);
    setExtraAllergens(profile.unsupported_allergens.join(", "));
    setBudget(profile.default_budget ? String(profile.default_budget) : "");
  }, []);

  const loadSession = useCallback(async () => {
    setAuthLoading(true);
    try {
      const profile = await fetchMe();
      syncUserFields(profile);
      await Promise.all([loadCart(), loadOrders()]);
    } catch {
      setUser(null);
      setCart(null);
      setOrders([]);
    } finally {
      setAuthLoading(false);
    }
  }, [loadCart, loadOrders, syncUserFields]);

  useEffect(() => {
    void checkBackend();
    void loadSession();
  }, [checkBackend, loadSession]);

  function toggleAllergen(allergen: string) {
    setSelectedAllergens((prev) =>
      prev.includes(allergen) ? prev.filter((a) => a !== allergen) : [...prev, allergen]
    );
  }

  function buildAllergensList(): string[] {
    const extras = extraAllergens
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    return [...selectedAllergens, ...extras];
  }

  async function handleAuthSubmit(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    setFormSuccess(null);

    if (!email.trim()) {
      setFormError("Please enter a valid email address.");
      return;
    }
    if (authMode === "signup" && password.length < 8) {
      setFormError("Password must be at least 8 characters long.");
      return;
    }
    if (authMode === "signup" && !name.trim()) {
      setFormError("Please enter your name.");
      return;
    }

    const parsedBudget = budget.trim() ? Number(budget) : null;
    if (parsedBudget !== null && (!Number.isInteger(parsedBudget) || parsedBudget <= 0)) {
      setFormError("Default budget must be a positive whole number in ₹.");
      return;
    }

    setSubmitting(true);
    try {
      const profile =
        authMode === "login"
          ? await login(email.trim(), password)
          : await signup({
              email: email.trim(),
              password,
              name: name.trim(),
              city,
              diet,
              allergens: buildAllergensList(),
              default_budget: parsedBudget,
              address_line: addressLine.trim() || undefined,
            });
      syncUserFields(profile);
      setPassword("");
      setFormSuccess(authMode === "login" ? "Signed in successfully." : "Account created and signed in.");
      await Promise.all([loadCart(), loadOrders()]);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleProfileUpdate(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    setFormSuccess(null);

    const parsedBudget = budget.trim() ? Number(budget) : null;
    if (parsedBudget !== null && (!Number.isInteger(parsedBudget) || parsedBudget <= 0)) {
      setFormError("Default budget must be a positive whole number in ₹.");
      return;
    }

    setSubmitting(true);
    try {
      const updated = await updateProfile({
        name: name.trim(),
        city,
        diet,
        allergens: buildAllergensList(),
        default_budget: parsedBudget,
      });
      syncUserFields(updated);
      setFormSuccess("Profile preferences saved.");
      await loadCart();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to update profile.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLogout() {
    setFormError(null);
    setFormSuccess(null);
    await logout();
    setUser(null);
    setCart(null);
    setOrders([]);
    setOrderPreview(null);
    setOrderSuccess(null);
    setSearchResults(null);
    setSelectedMenu(null);
    setFormSuccess("Signed out.");
  }

  async function handleAddAddress(e: FormEvent) {
    e.preventDefault();
    if (!newAddrLine.trim() || !user) return;
    setFormError(null);
    setFormSuccess(null);
    setSubmitting(true);
    try {
      const created = await addAddress({
        label: newAddrLabel.trim() || "Home",
        address_line: newAddrLine.trim(),
        city,
        is_default: user.addresses.length === 0,
      });
      setUser({ ...user, addresses: [...user.addresses, created] });
      setNewAddrLine("");
      setFormSuccess("Delivery address added.");
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to add address.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSearch(e?: FormEvent) {
    e?.preventDefault();
    setCommerceError(null);
    setCommerceLoading(true);
    try {
      const res = await searchRestaurants({
        city,
        query: searchQuery.trim() || undefined,
        cuisine: searchCuisine.trim() || undefined,
        max_price: searchMaxPrice.trim() ? Number(searchMaxPrice) : undefined,
        max_eta: searchMaxEta.trim() ? Number(searchMaxEta) : undefined,
      });
      setSearchResults(res);
      setSelectedMenu(null);
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setCommerceLoading(false);
    }
  }

  async function handleSelectRestaurant(restaurantId: string) {
    setCommerceError(null);
    setCommerceLoading(true);
    try {
      const menu = await fetchMenu(restaurantId);
      setSelectedMenu(menu);
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Failed to load menu.");
    } finally {
      setCommerceLoading(false);
    }
  }

  async function handleAddToCart(dishId: string) {
    setCommerceError(null);
    try {
      const updated = await addToCart(dishId, 1);
      setCart(updated);
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Could not add item.");
    }
  }

  async function handleUpdateQty(dishId: string, qty: number) {
    setCommerceError(null);
    try {
      const updated =
        qty <= 0 ? await removeCartItem(dishId) : await updateCartItem(dishId, qty);
      setCart(updated);
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Could not update quantity.");
    }
  }

  async function handleClearCart() {
    setCommerceError(null);
    try {
      const updated = await clearCart();
      setCart(updated);
      setOrderPreview(null);
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Could not clear cart.");
    }
  }

  async function handlePreviewOrder() {
    setCommerceError(null);
    setOrderSuccess(null);
    setOrderLoading(true);
    try {
      const preview = await previewOrder();
      setOrderPreview(preview);
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Could not preview order.");
    } finally {
      setOrderLoading(false);
    }
  }

  async function handleAuthorizeHighValue() {
    if (!orderPreview) return;
    setCommerceError(null);
    setOrderLoading(true);
    try {
      await authorizeHighValueOrder(orderPreview.confirmation_id);
      setOrderPreview({ ...orderPreview, high_value_confirmed: true });
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "High-value authorization failed.");
    } finally {
      setOrderLoading(false);
    }
  }

  async function handlePlaceOrder() {
    if (!orderPreview) return;
    setCommerceError(null);
    setOrderLoading(true);
    try {
      const placed = await placeOrder(orderPreview.confirmation_id);
      setOrderSuccess(placed);
      setOrderPreview(null);
      await Promise.all([loadCart(), loadOrders()]);
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Could not place order.");
    } finally {
      setOrderLoading(false);
    }
  }

  async function handleTrackOrder(orderId: string) {
    setCommerceError(null);
    try {
      const updated = await trackOrder(orderId);
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      if (orderSuccess?.id === updated.id) {
        setOrderSuccess(updated);
      }
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Could not track order.");
    }
  }

  async function handleCancelOrder(orderId: string) {
    setCommerceError(null);
    try {
      const updated = await cancelOrder(orderId, "Cancelled via web UI");
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      if (orderSuccess?.id === updated.id) {
        setOrderSuccess(updated);
      }
    } catch (err) {
      setCommerceError(err instanceof Error ? err.message : "Could not cancel order.");
    }
  }

  return (
    <div className="min-h-screen bg-surface-bg text-ink-primary">
      {/* Top Navbar */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-surface-card">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-primary font-bold text-white shadow-sm">
              TG
            </div>
            <div>
              <span className="text-lg font-bold tracking-tight text-ink-primary">
                Twiggy Genie
              </span>
              <span className="ml-2 rounded-full bg-brand-light px-2.5 py-0.5 text-[11px] font-semibold text-brand-hover">
                Phase 3
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold border ${
                connState === "connected"
                  ? "border-emerald-200 bg-emerald-50 text-status-veg"
                  : connState === "checking"
                    ? "border-amber-200 bg-brand-light text-brand-hover"
                    : "border-red-200 bg-red-50 text-status-nonveg"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  connState === "connected"
                    ? "bg-status-veg"
                    : connState === "checking"
                      ? "animate-pulse bg-brand-primary"
                      : "bg-status-nonveg"
                }`}
              />
              {connState === "connected"
                ? "Connected"
                : connState === "checking"
                  ? "Checking..."
                  : "Disconnected"}
            </span>
            <button
              type="button"
              onClick={() => void checkBackend()}
              className="rounded-lg border border-slate-200 bg-surface-card px-3 py-1.5 text-xs font-medium text-ink-secondary hover:border-brand-primary hover:text-brand-primary"
            >
              Re-check
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-8 sm:px-6">
        {health && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-surface-card px-4 py-2.5 text-xs text-ink-secondary shadow-sm">
            <span>
              Backend: <strong className="text-ink-primary">{health.service}</strong> v{health.version} ({health.environment}) via <code>/api/health</code>
            </span>
            {connError && <span className="text-status-nonveg">{connError}</span>}
          </div>
        )}

        {/* Auth & Profile Card */}
        <section className="rounded-2xl border border-slate-200 bg-surface-card p-6 shadow-sm">
          {formError && (
            <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-status-nonveg">
              {formError}
            </div>
          )}
          {formSuccess && (
            <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-status-veg">
              {formSuccess}
            </div>
          )}

          {authLoading ? (
            <p className="text-sm text-ink-secondary">Checking session...</p>
          ) : user ? (
            <div>
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-lg font-bold text-ink-primary">
                    Profile &amp; Safety Preferences
                  </h2>
                  <p className="text-xs text-ink-secondary">
                    Signed in as <strong className="text-ink-primary">{user.email}</strong>
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-ink-secondary hover:border-status-nonveg hover:text-status-nonveg"
                >
                  Sign out
                </button>
              </div>

              {user.has_unsupported_allergens && (
                <div className="mt-4 rounded-xl border border-amber-300 bg-brand-light px-4 py-2.5 text-xs text-ink-primary">
                  <strong className="text-brand-hover">Safety notice:</strong> Your profile includes allergen(s) not tracked in the dataset (
                  <code>{user.unsupported_allergens.join(", ")}</code>). Ordering fails closed when safety cannot be verified.
                </div>
              )}

              <form onSubmit={handleProfileUpdate} className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <label className="block text-xs font-medium text-ink-secondary">Name</label>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-secondary">City</label>
                  <select
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  >
                    {SUPPORTED_CITIES.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-secondary">Dietary Preference</label>
                  <select
                    value={diet}
                    onChange={(e) => setDiet(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  >
                    {SUPPORTED_DIETS.map((d) => (
                      <option key={d.value} value={d.value}>{d.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-secondary">Default Budget (₹)</label>
                  <input
                    type="number"
                    min={1}
                    placeholder="e.g. 500"
                    value={budget}
                    onChange={(e) => setBudget(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  />
                </div>

                <div className="sm:col-span-2 lg:col-span-4">
                  <label className="block text-xs font-medium text-ink-secondary">Allergens</label>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {CANONICAL_ALLERGENS.map((a) => (
                      <label
                        key={a}
                        className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${
                          selectedAllergens.includes(a)
                            ? "border-brand-primary bg-brand-light text-brand-hover"
                            : "border-slate-200 bg-surface-bg text-ink-secondary"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={selectedAllergens.includes(a)}
                          onChange={() => toggleAllergen(a)}
                          className="accent-brand-primary"
                        />
                        {a}
                      </label>
                    ))}
                  </div>
                </div>

                <div className="sm:col-span-2 lg:col-span-3">
                  <label className="block text-xs font-medium text-ink-secondary">
                    Other Allergens (comma-separated, e.g. fish)
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. fish"
                    value={extraAllergens}
                    onChange={(e) => setExtraAllergens(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  />
                </div>

                <div className="flex items-end justify-end">
                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full rounded-lg bg-brand-primary px-5 py-2 text-sm font-semibold text-white transition hover:bg-brand-hover disabled:opacity-50"
                  >
                    {submitting ? "Saving..." : "Save Profile"}
                  </button>
                </div>
              </form>

              {/* Saved Addresses */}
              <div className="mt-6 border-t border-slate-100 pt-5">
                <h3 className="text-sm font-semibold text-ink-primary">Saved Delivery Addresses</h3>
                {user.addresses.length === 0 ? (
                  <p className="mt-1.5 text-xs text-ink-secondary">No saved addresses yet.</p>
                ) : (
                  <ul className="mt-2 grid gap-2 sm:grid-cols-2">
                    {user.addresses.map((addr) => (
                      <li
                        key={addr.id}
                        className="flex items-center justify-between rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-xs"
                      >
                        <div>
                          <span className="font-semibold text-brand-hover">{addr.label}</span>
                          <span className="mx-1.5 text-slate-300">•</span>
                          <span className="text-ink-primary">{addr.address_line}</span>
                          <span className="ml-1.5 text-ink-secondary">({addr.city})</span>
                        </div>
                        {addr.is_default && (
                          <span className="rounded bg-brand-light px-2 py-0.5 text-[10px] font-semibold text-brand-hover">
                            Default
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                )}

                <form onSubmit={handleAddAddress} className="mt-3 flex flex-wrap gap-2">
                  <input
                    type="text"
                    value={newAddrLabel}
                    onChange={(e) => setNewAddrLabel(e.target.value)}
                    placeholder="Label"
                    className="w-28 rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  />
                  <input
                    type="text"
                    value={newAddrLine}
                    onChange={(e) => setNewAddrLine(e.target.value)}
                    placeholder="New delivery address..."
                    minLength={3}
                    className="flex-1 min-w-[200px] rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  />
                  <button
                    type="submit"
                    disabled={submitting || newAddrLine.trim().length < 3}
                    className="rounded-lg border border-brand-primary px-4 py-2 text-xs font-semibold text-brand-primary hover:bg-brand-light disabled:opacity-50"
                  >
                    Add Address
                  </button>
                </form>
              </div>
            </div>
          ) : (
            <div>
              <div className="mb-6 flex gap-2 border-b border-slate-100 pb-4">
                <button
                  type="button"
                  onClick={() => {
                    setAuthMode("login");
                    setFormError(null);
                  }}
                  className={`rounded-lg px-4 py-2 text-sm font-semibold transition ${
                    authMode === "login"
                      ? "bg-brand-primary text-white"
                      : "bg-surface-bg text-ink-secondary hover:bg-brand-light"
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setAuthMode("signup");
                    setFormError(null);
                  }}
                  className={`rounded-lg px-4 py-2 text-sm font-semibold transition ${
                    authMode === "signup"
                      ? "bg-brand-primary text-white"
                      : "bg-surface-bg text-ink-secondary hover:bg-brand-light"
                  }`}
                >
                  Create Account
                </button>
              </div>

              <form onSubmit={handleAuthSubmit} className="grid gap-4 sm:grid-cols-2">
                <div className={authMode === "login" ? "sm:col-span-2" : ""}>
                  <label className="block text-xs font-medium text-ink-secondary">Email</label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  />
                </div>
                <div className={authMode === "login" ? "sm:col-span-2" : ""}>
                  <label className="block text-xs font-medium text-ink-secondary">
                    Password {authMode === "signup" && "(min 8 chars)"}
                  </label>
                  <input
                    type="password"
                    required
                    minLength={authMode === "signup" ? 8 : 1}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                  />
                </div>

                {authMode === "signup" && (
                  <>
                    <div>
                      <label className="block text-xs font-medium text-ink-secondary">Name</label>
                      <input
                        type="text"
                        required
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        placeholder="Your name"
                        className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-ink-secondary">City</label>
                      <select
                        value={city}
                        onChange={(e) => setCity(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                      >
                        {SUPPORTED_CITIES.map((c) => (
                          <option key={c} value={c}>{c}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-ink-secondary">Dietary Preference</label>
                      <select
                        value={diet}
                        onChange={(e) => setDiet(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                      >
                        {SUPPORTED_DIETS.map((d) => (
                          <option key={d.value} value={d.value}>{d.label}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-ink-secondary">Default Budget (₹, optional)</label>
                      <input
                        type="number"
                        min={1}
                        placeholder="e.g. 500"
                        value={budget}
                        onChange={(e) => setBudget(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-medium text-ink-secondary">Delivery Address (optional)</label>
                      <input
                        type="text"
                        placeholder="e.g. Indiranagar 100ft Road"
                        value={addressLine}
                        onChange={(e) => setAddressLine(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-medium text-ink-secondary">Allergens</label>
                      <div className="mt-2 flex flex-wrap gap-2">
                        {CANONICAL_ALLERGENS.map((a) => (
                          <label
                            key={a}
                            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${
                              selectedAllergens.includes(a)
                                ? "border-brand-primary bg-brand-light text-brand-hover"
                                : "border-slate-200 bg-surface-bg text-ink-secondary"
                            }`}
                          >
                            <input
                              type="checkbox"
                              checked={selectedAllergens.includes(a)}
                              onChange={() => toggleAllergen(a)}
                              className="accent-brand-primary"
                            />
                            {a}
                          </label>
                        ))}
                      </div>
                    </div>
                  </>
                )}

                <div className="sm:col-span-2 flex justify-end pt-2">
                  <button
                    type="submit"
                    disabled={submitting}
                    className="rounded-lg bg-brand-primary px-6 py-2.5 text-sm font-semibold text-white transition hover:bg-brand-hover disabled:opacity-50"
                  >
                    {submitting
                      ? "Please wait..."
                      : authMode === "login"
                        ? "Sign In"
                        : "Create Account"}
                  </button>
                </div>
              </form>
            </div>
          )}
        </section>

        {/* Phase 5: Twiggy Genie Conversational AI Assistant */}
        {user && (
          <GenieChat
            onCartSync={async (updated) => {
              if (updated) {
                setCart(updated);
              } else {
                await loadCart();
              }
            }}
            onOrderSync={loadOrders}
          />
        )}

        {/* Phase 2 Commerce Verification Section */}
        {user && (
          <div className="grid gap-6 lg:grid-cols-3">
            {/* Left 2 columns: Discovery & Menu */}
            <section className="lg:col-span-2 rounded-2xl border border-slate-200 bg-surface-card p-6 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-lg font-bold text-ink-primary">
                    Restaurant Discovery &amp; Menus
                  </h2>
                  <p className="text-xs text-ink-secondary">
                    Filtered deterministically by your profile ({user.diet}, {city})
                  </p>
                </div>
              </div>

              {commerceError && (
                <div className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-status-nonveg">
                  {commerceError}
                </div>
              )}

              <form onSubmit={handleSearch} className="mt-4 grid gap-3 sm:grid-cols-5">
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Dish or restaurant..."
                  className="sm:col-span-2 rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                />
                <input
                  type="text"
                  value={searchCuisine}
                  onChange={(e) => setSearchCuisine(e.target.value)}
                  placeholder="Cuisine..."
                  className="rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                />
                <input
                  type="number"
                  min={1}
                  value={searchMaxPrice}
                  onChange={(e) => setSearchMaxPrice(e.target.value)}
                  placeholder="Max ₹"
                  className="rounded-lg border border-slate-200 bg-surface-bg px-3 py-2 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={commerceLoading}
                  className="rounded-lg bg-brand-primary px-4 py-2 text-xs font-semibold text-white hover:bg-brand-hover disabled:opacity-50"
                >
                  {commerceLoading ? "Searching..." : "Search"}
                </button>
              </form>

              {selectedMenu ? (
                <div className="mt-6">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-brand-light px-4 py-3">
                    <div>
                      <h3 className="text-sm font-bold text-ink-primary">
                        {selectedMenu.restaurant_name} ({selectedMenu.restaurant_id})
                      </h3>
                      <p className="text-xs text-ink-secondary">
                        {selectedMenu.cuisine} • ★ {selectedMenu.rating} • {selectedMenu.distance_km} km • {selectedMenu.total} eligible dishes
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setSelectedMenu(null)}
                      className="rounded-lg border border-brand-primary bg-white px-3 py-1 text-xs font-semibold text-brand-primary hover:bg-brand-light"
                    >
                      Back to restaurants
                    </button>
                  </div>

                  {selectedMenu.dishes.length === 0 ? (
                    <p className="mt-4 text-xs text-ink-secondary">
                      No dishes match your dietary and allergen constraints at this restaurant.
                    </p>
                  ) : (
                    <div className="mt-4 grid gap-3 sm:grid-cols-2">
                      {selectedMenu.dishes.map((dish) => (
                        <div
                          key={dish.id}
                          className="flex flex-col justify-between rounded-xl border border-slate-200 p-3.5 hover:border-brand-primary/50"
                        >
                          <div>
                            <div className="flex items-start justify-between gap-2">
                              <h4 className="text-sm font-semibold text-ink-primary">
                                {dish.name}
                              </h4>
                              <span className="text-sm font-bold text-ink-primary">
                                ₹{dish.price}
                              </span>
                            </div>
                            <div className="mt-1.5 flex flex-wrap items-center gap-2">
                              <DietBadge vegType={dish.veg_type} jain={dish.jain_friendly} />
                              <span className="text-[11px] text-ink-secondary">
                                • {dish.eta_minutes} min ETA
                              </span>
                              <span className="text-[11px] text-ink-secondary">
                                • Spice {dish.spice_level}/5
                              </span>
                            </div>
                            {dish.allergens.length > 0 && (
                              <p className="mt-1.5 text-[11px] text-ink-secondary">
                                Allergens: {dish.allergens.join(", ")}
                              </p>
                            )}
                          </div>
                          <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2.5">
                            <span className="text-[11px] text-ink-secondary">
                              ID: {dish.id} • ★ {dish.rating}
                            </span>
                            <button
                              type="button"
                              onClick={() => void handleAddToCart(dish.id)}
                              className="rounded-lg bg-brand-primary px-3 py-1 text-xs font-semibold text-white hover:bg-brand-hover"
                            >
                              + Add
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : searchResults ? (
                <div className="mt-6">
                  <p className="mb-3 text-xs text-ink-secondary">
                    Found <strong>{searchResults.total}</strong> open restaurants in{" "}
                    <strong>{searchResults.city}</strong>
                    {searchResults.used_city_centre_fallback && " (city-centre coordinates)"}.
                  </p>
                  {searchResults.restaurants.length === 0 ? (
                    <div className="rounded-xl border border-slate-200 bg-surface-bg p-4 text-xs text-ink-secondary">
                      No open restaurants have eligible dishes matching all your constraints.
                    </div>
                  ) : (
                    <div className="grid gap-3 sm:grid-cols-2">
                      {searchResults.restaurants.map((rest) => (
                        <div
                          key={rest.id}
                          className="flex flex-col justify-between rounded-xl border border-slate-200 p-4 hover:border-brand-primary/60"
                        >
                          <div>
                            <div className="flex items-start justify-between gap-2">
                              <h3 className="text-sm font-bold text-ink-primary">
                                {rest.name}
                              </h3>
                              <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-bold text-status-veg">
                                ★ {rest.rating}
                              </span>
                            </div>
                            <p className="mt-1 text-xs text-ink-secondary">
                              {rest.cuisine} • {rest.estimated_delivery_minutes} min ETA • {rest.distance_km} km
                            </p>
                            <p className="mt-1 text-xs text-ink-secondary">
                              {rest.matching_dish_count} eligible dishes (₹{rest.min_dish_price}–₹{rest.max_dish_price})
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => void handleSelectRestaurant(rest.id)}
                            className="mt-3 w-full rounded-lg border border-brand-primary py-1.5 text-xs font-semibold text-brand-primary hover:bg-brand-light"
                          >
                            View Menu ({rest.id})
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <p className="mt-5 text-xs text-ink-secondary">
                  Click <strong>Search</strong> to discover open restaurants matching your dietary and allergen profile.
                </p>
              )}
            </section>

            {/* Right column: Live Cart */}
            <aside className="rounded-2xl border border-slate-200 bg-surface-card p-6 shadow-sm h-fit">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <h2 className="text-lg font-bold text-ink-primary">Your Cart</h2>
                {cart && cart.items.length > 0 && (
                  <button
                    type="button"
                    onClick={() => void handleClearCart()}
                    className="text-xs font-semibold text-status-nonveg hover:underline"
                  >
                    Clear
                  </button>
                )}
              </div>

              {!cart || cart.items.length === 0 ? (
                <p className="mt-4 text-xs text-ink-secondary">
                  Your cart is empty. Add eligible dishes from a restaurant menu.
                </p>
              ) : (
                <div className="mt-4 space-y-4">
                  <div className="rounded-lg bg-brand-light px-3 py-2 text-xs">
                    <div className="font-semibold text-ink-primary">{cart.restaurant_name}</div>
                    {cart.estimated_delivery_minutes !== null && (
                      <div className="text-ink-secondary">
                        Simulated ETA: {cart.estimated_delivery_minutes} mins
                      </div>
                    )}
                  </div>

                  {cart.availability_warning && (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-status-nonveg">
                      {cart.availability_warning}
                    </div>
                  )}

                  {cart.compatibility_errors && cart.compatibility_errors.length > 0 && (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-status-nonveg space-y-1">
                      <div className="font-semibold">Cart Compatibility Issues:</div>
                      {cart.compatibility_errors.map((err, idx) => (
                        <div key={idx}>
                          [{err.code}] {err.message}
                        </div>
                      ))}
                    </div>
                  )}

                  <ul className="space-y-3">
                    {cart.items.map((item) => (
                      <li
                        key={item.id}
                        className="flex items-center justify-between gap-2 border-b border-slate-100 pb-2.5 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate font-semibold text-ink-primary">
                            {item.dish_name}
                          </div>
                          <div className="text-ink-secondary">
                            ₹{item.unit_price} × {item.quantity} ={" "}
                            <strong className="text-ink-primary">₹{item.line_total}</strong>
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void handleUpdateQty(item.dish_id, item.quantity - 1)}
                            className="h-6 w-6 rounded border border-slate-200 text-xs font-bold text-ink-primary hover:border-brand-primary"
                          >
                            -
                          </button>
                          <span className="w-5 text-center font-semibold">{item.quantity}</span>
                          <button
                            type="button"
                            onClick={() => void handleUpdateQty(item.dish_id, item.quantity + 1)}
                            className="h-6 w-6 rounded border border-slate-200 text-xs font-bold text-brand-primary hover:border-brand-primary"
                          >
                            +
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>

                  <dl className="space-y-1.5 border-t border-slate-200 pt-3 text-xs">
                    <div className="flex justify-between">
                      <dt className="text-ink-secondary">Cart Total</dt>
                      <dd className="text-sm font-bold text-ink-primary">₹{cart.total_amount}</dd>
                    </div>
                    {cart.budget_limit !== null && (
                      <div className="flex justify-between">
                        <dt className="text-ink-secondary">Remaining Budget (of ₹{cart.budget_limit})</dt>
                        <dd
                          className={`font-semibold ${
                            (cart.remaining_budget ?? 0) >= 0 ? "text-status-veg" : "text-status-nonveg"
                          }`}
                        >
                          ₹{cart.remaining_budget}
                        </dd>
                      </div>
                    )}
                    {cart.requires_high_value_confirm && (
                      <div className="rounded bg-brand-light px-2.5 py-1.5 text-[11px] font-medium text-brand-hover">
                        Exceeds ₹2,000 — requires additional explicit authorization during checkout.
                      </div>
                    )}
                  </dl>

                  <button
                    type="button"
                    disabled={orderLoading}
                    onClick={() => void handlePreviewOrder()}
                    className="w-full rounded-xl bg-brand-primary py-2.5 text-sm font-semibold text-white transition hover:bg-brand-hover disabled:opacity-50"
                  >
                    {orderLoading ? "Preparing preview..." : "Checkout (Preview Order)"}
                  </button>
                </div>
              )}
            </aside>
          </div>
        )}

        {/* Phase 3: Order Preview & Explicit Confirmation */}
        {user && orderPreview && (
          <section className="rounded-2xl border-2 border-brand-primary bg-surface-card p-6 shadow-md">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-lg font-bold text-ink-primary">
                  Order Preview &amp; Explicit Confirmation
                </h2>
                <p className="text-xs text-ink-secondary">
                  Simulated ordering only — no real payment or delivery occurs. Expires at{" "}
                  {new Date(orderPreview.expires_at).toLocaleTimeString()}.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOrderPreview(null)}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-ink-secondary hover:border-status-nonveg hover:text-status-nonveg"
              >
                Edit / Cancel Preview
              </button>
            </div>

            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <div className="space-y-2 text-xs">
                <div>
                  <span className="text-ink-secondary">Restaurant: </span>
                  <strong className="text-ink-primary">
                    {orderPreview.restaurant_name} ({orderPreview.restaurant_id})
                  </strong>
                </div>
                <div>
                  <span className="text-ink-secondary">Delivery Address: </span>
                  <strong className="text-ink-primary">{orderPreview.delivery_address}</strong>
                </div>
                <div>
                  <span className="text-ink-secondary">Simulated ETA: </span>
                  <strong className="text-ink-primary">
                    {orderPreview.estimated_delivery_minutes} mins
                  </strong>
                </div>
                <div>
                  <span className="text-ink-secondary">Total Amount: </span>
                  <strong className="text-base text-ink-primary">₹{orderPreview.total_amount}</strong>
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 bg-surface-bg p-3 text-xs">
                <div className="mb-2 font-semibold text-ink-primary">Itemized Summary</div>
                <ul className="space-y-1">
                  {orderPreview.items.map((item) => (
                    <li key={item.dish_id} className="flex justify-between">
                      <span>
                        {item.dish_name} × {item.quantity}
                      </span>
                      <span className="font-semibold">₹{item.line_total}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {orderPreview.requires_high_value_confirm && !orderPreview.high_value_confirmed && (
              <div className="mt-4 rounded-xl border border-amber-300 bg-brand-light p-4 text-xs">
                <p className="font-semibold text-brand-hover">
                  High-Value Order Protection (&gt; ₹2,000)
                </p>
                <p className="mt-1 text-ink-primary">
                  This order total (₹{orderPreview.total_amount}) exceeds ₹2,000. Please explicitly
                  authorize this high-value order before placing it.
                </p>
                <button
                  type="button"
                  disabled={orderLoading}
                  onClick={() => void handleAuthorizeHighValue()}
                  className="mt-3 rounded-lg bg-brand-hover px-4 py-2 text-xs font-semibold text-white hover:bg-brand-primary disabled:opacity-50"
                >
                  Authorize High-Value Order (₹{orderPreview.total_amount})
                </button>
              </div>
            )}

            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <button
                type="button"
                disabled={
                  orderLoading ||
                  (orderPreview.requires_high_value_confirm && !orderPreview.high_value_confirmed)
                }
                onClick={() => void handlePlaceOrder()}
                className="rounded-xl bg-status-veg px-6 py-2.5 text-sm font-semibold text-white transition hover:opacity-90 disabled:opacity-40"
              >
                {orderLoading ? "Placing..." : "Confirm & Place Simulated Order"}
              </button>
            </div>
          </section>
        )}

        {/* Phase 3: Order Success Banner */}
        {user && orderSuccess && (
          <section className="rounded-2xl border border-emerald-300 bg-emerald-50 p-5 text-sm text-ink-primary">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <strong className="text-status-veg">Simulated Order Placed!</strong>{" "}
                Order <code>{orderSuccess.id}</code> at{" "}
                <strong>{orderSuccess.restaurant_name}</strong> — ₹{orderSuccess.total_amount} (
                {orderSuccess.status})
              </div>
              <button
                type="button"
                onClick={() => setOrderSuccess(null)}
                className="text-xs font-semibold text-ink-secondary hover:underline"
              >
                Dismiss
              </button>
            </div>
          </section>
        )}

        {/* Phase 3: Order History & Simulated Tracking */}
        {user && (
          <section className="rounded-2xl border border-slate-200 bg-surface-card p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
              <div>
                <h2 className="text-lg font-bold text-ink-primary">
                  Order History &amp; Simulated Tracking
                </h2>
                <p className="text-xs text-ink-secondary">
                  Simulated lifecycle: PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED (cancellable during PLACED/ACCEPTED).
                </p>
              </div>
              <button
                type="button"
                onClick={() => void loadOrders()}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-ink-secondary hover:border-brand-primary hover:text-brand-primary"
              >
                Refresh All
              </button>
            </div>

            {orders.length === 0 ? (
              <p className="mt-4 text-xs text-ink-secondary">No simulated orders placed yet.</p>
            ) : (
              <div className="mt-4 space-y-4">
                {orders.map((ord) => (
                  <div
                    key={ord.id}
                    className="rounded-xl border border-slate-200 bg-surface-bg p-4 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-bold text-ink-primary">{ord.restaurant_name}</span>
                        <span className="mx-2 text-slate-300">•</span>
                        <span className="font-mono text-[11px] text-ink-secondary">{ord.id}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                            ord.status === "CANCELLED"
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
                          onClick={() => void handleTrackOrder(ord.id)}
                          className="rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-primary hover:border-brand-primary"
                        >
                          Track
                        </button>
                        {ord.can_cancel && (
                          <button
                            type="button"
                            onClick={() => void handleCancelOrder(ord.id)}
                            className="rounded border border-red-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-status-nonveg hover:bg-red-50"
                          >
                            Cancel Order
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="mt-2 text-ink-secondary">
                      Total: <strong className="text-ink-primary">₹{ord.total_amount}</strong> • ETA:{" "}
                      {ord.eta_minutes} mins • To: {ord.delivery_address}
                    </div>

                    <div className="mt-2 flex flex-wrap gap-2">
                      {ord.items.map((item) => (
                        <span
                          key={item.id}
                          className="rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px]"
                        >
                          {item.dish_name_snapshot} × {item.quantity} (₹{item.line_total})
                        </span>
                      ))}
                    </div>

                    <div className="mt-3 border-t border-slate-200 pt-2">
                      <span className="font-semibold text-ink-primary">Status Timeline: </span>
                      <span className="text-ink-secondary">
                        {ord.status_events.map((ev) => ev.status).join(" → ")}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
