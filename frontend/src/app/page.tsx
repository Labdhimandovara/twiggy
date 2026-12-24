"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import AuthOnboarding from "@/components/AuthOnboarding";
import CartPanel from "@/components/CartPanel";
import CommerceDiscovery from "@/components/CommerceDiscovery";
import FoodMemoryPanel from "@/components/FoodMemoryPanel";
import GenieChat from "@/components/GenieChat";
import GenieSafetyShield from "@/components/GenieSafetyShield";
import OrderTrackingSection from "@/components/OrderTrackingSection";
import {
  CartState,
  MenuResponse,
  OrderOut,
  OrderPreview,
  RestaurantSearchResponse,
  SUPPORTED_CITIES,
  UserProfile,
  addAddress,
  addFavorite,
  addToCart,
  authorizeHighValueOrder,
  cancelOrder,
  clearCart,
  fetchCart,
  fetchFoodMemory,
  fetchHealth,
  fetchMe,
  fetchMenu,
  fetchOrders,
  login,
  logout,
  placeOrder,
  previewOrder,
  removeCartItem,
  removeFavorite,
  searchRestaurants,
  signup,
  trackOrder,
  updateCartItem,
  updateProfile,
} from "@/lib/api";

type ConnectionState = "checking" | "connected" | "disconnected";
type AuthMode = "login" | "signup";

export default function HomePage() {
  const [connState, setConnState] = useState<ConnectionState>("checking");
  const [connError, setConnError] = useState<string | null>(null);

  const [user, setUser] = useState<UserProfile | null>(null);
  const [authLoading, setAuthLoading] = useState<boolean>(true);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [showProfileEditor, setShowProfileEditor] = useState<boolean>(false);
  const [mobileCartOpen, setMobileCartOpen] = useState<boolean>(false);
  const [memoryOpen, setMemoryOpen] = useState<boolean>(false);
  const [favoriteDishIds, setFavoriteDishIds] = useState<Set<string>>(new Set());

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

  // Commerce state
  const [searchQuery, setSearchQuery] = useState("");
  const [searchCuisine, setSearchCuisine] = useState("");
  const [searchMaxPrice, setSearchMaxPrice] = useState("");
  const [searchMaxEta, setSearchMaxEta] = useState("");
  const [searchResults, setSearchResults] = useState<RestaurantSearchResponse | null>(null);
  const [selectedMenu, setSelectedMenu] = useState<MenuResponse | null>(null);
  const [cart, setCart] = useState<CartState | null>(null);
  const [commerceError, setCommerceError] = useState<string | null>(null);
  const [commerceLoading, setCommerceLoading] = useState<boolean>(false);

  // Order Preview, Confirmation & History state
  const [orderPreview, setOrderPreview] = useState<OrderPreview | null>(null);
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [orderSuccess, setOrderSuccess] = useState<OrderOut | null>(null);
  const [orderLoading, setOrderLoading] = useState<boolean>(false);
  const [orderError, setOrderError] = useState<string | null>(null);

  useEffect(() => {
    if (orderPreview && cart && orderPreview.cart_version !== cart.version) {
      setOrderPreview(null);
    }
  }, [cart, orderPreview]);

  // Chat state mirrored for Safety Shield
  const [chatConfirmState, setChatConfirmState] = useState<string>("BROWSING");
  const [chatPreview, setChatPreview] = useState<OrderPreview | null>(null);

  const checkBackend = useCallback(async () => {
    setConnState("checking");
    setConnError(null);
    try {
      await fetchHealth();
      setConnState("connected");
    } catch (err) {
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
    setShowProfileEditor(false);
    setMobileCartOpen(false);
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

  async function handleSearch(e?: FormEvent, overrideCuisine?: string) {
    e?.preventDefault();
    setCommerceError(null);
    setCommerceLoading(true);
    const activeCuisine = overrideCuisine !== undefined ? overrideCuisine : searchCuisine;
    try {
      const res = await searchRestaurants({
        city,
        query: searchQuery.trim() || undefined,
        cuisine: activeCuisine.trim() || undefined,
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
      setOrderPreview(null);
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
      setOrderPreview(null);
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
    setOrderError(null);
    setOrderSuccess(null);
    setOrderLoading(true);
    try {
      const preview = await previewOrder();
      setOrderPreview(preview);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not preview order.";
      setOrderError(msg);
      setCommerceError(msg);
    } finally {
      setOrderLoading(false);
    }
  }

  async function handleAuthorizeHighValue() {
    if (!orderPreview) return;
    setCommerceError(null);
    setOrderError(null);
    setOrderLoading(true);
    try {
      await authorizeHighValueOrder(orderPreview.confirmation_id);
      setOrderPreview({ ...orderPreview, high_value_confirmed: true });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "High-value authorization failed.";
      setOrderError(msg);
      setCommerceError(msg);
    } finally {
      setOrderLoading(false);
    }
  }

  async function handlePlaceOrder() {
    if (!orderPreview) return;
    setCommerceError(null);
    setOrderError(null);
    setOrderLoading(true);
    try {
      const placed = await placeOrder(orderPreview.confirmation_id);
      setOrderSuccess(placed);
      setOrderPreview(null);
      setMobileCartOpen(false);
      await Promise.all([loadCart(), loadOrders()]);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not place order.";
      setOrderError(msg);
      setCommerceError(msg);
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

  const handleChatStateChange = useCallback((state: string, preview: OrderPreview | null) => {
    setChatConfirmState(state);
    setChatPreview(preview);
  }, []);

  const activePreview = chatPreview || orderPreview;

  return (
    <div className="min-h-screen bg-surface-bg text-ink-primary pb-20 lg:pb-10">
      {/* Clean Consumer Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-primary text-sm font-extrabold text-white shadow-sm">
              TG
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-lg font-extrabold tracking-tight text-ink-primary">
                  Twiggy Genie
                </span>
                {user && (
                  <span className="hidden sm:inline-block rounded-full bg-brand-light px-2.5 py-0.5 text-[11px] font-bold text-brand-hover">
                    {user.city}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-ink-secondary">Good food. Just a wish away.</p>
            </div>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            {user && (
              <>
                <button
                  type="button"
                  onClick={() => setShowProfileEditor((prev) => !prev)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-ink-primary hover:border-brand-primary hover:text-brand-primary transition"
                >
                  {showProfileEditor ? "Close Preferences" : "Preferences"}
                </button>
                <button
                  type="button"
                  onClick={() => setMobileCartOpen(true)}
                  className="lg:hidden rounded-xl bg-brand-primary px-3 py-1.5 text-xs font-bold text-white shadow-sm"
                >
                  Cart ({cart?.total_items ?? 0})
                </button>
              </>
            )}
            <Link
              href="/connect"
              className="hidden sm:inline-flex rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-ink-secondary hover:border-brand-primary hover:text-brand-primary transition"
            >
              Connect AI Assistant
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 sm:px-6">
        {/* Connection Warnings Only When Relevant */}
        {connState === "checking" && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-amber-200 bg-brand-light px-4 py-3 text-xs text-brand-hover shadow-sm">
            <span>
              Waking service (cold starts can take up to 30–50 seconds)...
            </span>
          </div>
        )}
        {connState === "disconnected" && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-status-nonveg shadow-sm"
          >
            <span>
              Service temporarily unavailable ({connError || "connection failed"}). Your inputs are preserved.
            </span>
            <button
              type="button"
              onClick={() => void checkBackend()}
              className="rounded-xl border border-red-300 bg-white px-3 py-1.5 text-xs font-bold text-status-nonveg hover:bg-red-100"
            >
              Retry
            </button>
          </div>
        )}

        {/* Signed-in Profile Summary Bar OR Unauthenticated Landing + Onboarding */}
        {!user || showProfileEditor ? (
          <AuthOnboarding
            user={user}
            authLoading={authLoading}
            authMode={authMode}
            setAuthMode={(m) => {
              setAuthMode(m);
              setFormError(null);
            }}
            submitting={submitting}
            formError={formError}
            formSuccess={formSuccess}
            email={email}
            setEmail={setEmail}
            password={password}
            setPassword={setPassword}
            name={name}
            setName={setName}
            city={city}
            setCity={setCity}
            diet={diet}
            setDiet={setDiet}
            selectedAllergens={selectedAllergens}
            toggleAllergen={toggleAllergen}
            extraAllergens={extraAllergens}
            setExtraAllergens={setExtraAllergens}
            budget={budget}
            setBudget={setBudget}
            addressLine={addressLine}
            setAddressLine={setAddressLine}
            newAddrLabel={newAddrLabel}
            setNewAddrLabel={setNewAddrLabel}
            newAddrLine={newAddrLine}
            setNewAddrLine={setNewAddrLine}
            onAuthSubmit={handleAuthSubmit}
            onProfileUpdate={handleProfileUpdate}
            onAddAddress={handleAddAddress}
            onLogout={handleLogout}
            onCloseProfile={user ? () => setShowProfileEditor(false) : undefined}
          />
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm text-xs">
            <div className="flex flex-wrap items-center gap-2 sm:gap-3">
              <span className="font-bold text-ink-primary">Hi, {user.name}</span>
              <span className="rounded-full bg-brand-light px-2.5 py-0.5 font-semibold text-brand-hover">
                {user.city}
              </span>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-semibold text-status-veg border border-emerald-200 uppercase">
                {user.diet}
              </span>
              <span className="text-ink-secondary">
                Allergens:{" "}
                <strong className="text-ink-primary">
                  {user.allergens.length > 0 ? user.allergens.join(", ") : "None"}
                </strong>
              </span>
              <span className="text-ink-secondary">
                Budget:{" "}
                <strong className="text-ink-primary">
                  {user.default_budget ? `₹${user.default_budget}` : "No limit"}
                </strong>
              </span>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMemoryOpen(true)}
                className="rounded-lg border border-orange-200 bg-brand-light px-2.5 py-1 font-bold text-brand-primary hover:bg-orange-100"
              >
                ♥ Memory &amp; Reorder
              </button>
              <button
                type="button"
                onClick={() => setShowProfileEditor(true)}
                className="font-bold text-brand-primary hover:underline"
              >
                Edit City, Diet &amp; Budget
              </button>
            </div>
          </div>
        )}

        {/* Signed-In Main Workspace: 8-col Main + 4-col Persistent Desktop Cart */}
        {user && (
          <div className="grid gap-6 lg:grid-cols-12 items-start">
            <div className="lg:col-span-8 flex flex-col gap-6 min-w-0">
              <GenieChat
                cart={cart}
                onCartSync={async (updated) => {
                  if (updated) {
                    setCart(updated);
                  } else {
                    await loadCart();
                  }
                }}
                onOrderSync={loadOrders}
                onUpdateQty={handleUpdateQty}
                onStateChange={handleChatStateChange}
              />

              <GenieSafetyShield
                user={user}
                cart={cart}
                searchResults={searchResults}
                selectedMenu={selectedMenu}
                orderPreview={activePreview}
                confirmationState={chatConfirmState}
              />

              {orderSuccess && (
                <section
                  aria-label="Order Confirmation"
                  className="rounded-2xl border border-emerald-300 bg-emerald-50 p-4 text-xs sm:text-sm text-ink-primary animate-fade-in"
                >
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

              <CommerceDiscovery
                city={city}
                userDiet={user.diet}
                cart={cart}
                searchQuery={searchQuery}
                setSearchQuery={setSearchQuery}
                searchCuisine={searchCuisine}
                setSearchCuisine={setSearchCuisine}
                searchMaxPrice={searchMaxPrice}
                setSearchMaxPrice={setSearchMaxPrice}
                searchMaxEta={searchMaxEta}
                setSearchMaxEta={setSearchMaxEta}
                searchResults={searchResults}
                selectedMenu={selectedMenu}
                setSelectedMenu={setSelectedMenu}
                commerceError={commerceError}
                commerceLoading={commerceLoading}
                onSearch={handleSearch}
                onSelectRestaurant={handleSelectRestaurant}
                onAddToCart={handleAddToCart}
                onUpdateQty={handleUpdateQty}
                favoriteDishIds={favoriteDishIds}
                onToggleFavoriteDish={async (dishId) => {
                  try {
                    const updated = favoriteDishIds.has(dishId)
                      ? await removeFavorite("dish", dishId)
                      : await addFavorite("dish", dishId);
                    setFavoriteDishIds(
                      new Set(updated.filter((f) => f.item_type === "dish").map((f) => f.item_id))
                    );
                  } catch {
                    // ignore
                  }
                }}
              />

              <OrderTrackingSection
                orders={orders}
                onRefreshAll={loadOrders}
                onTrackOrder={handleTrackOrder}
                onCancelOrder={handleCancelOrder}
              />
            </div>

            {/* Persistent Desktop Cart Panel */}
            <aside className="hidden lg:block lg:col-span-4 lg:sticky lg:top-20">
              <CartPanel
                cart={cart}
                orderPreview={orderPreview}
                orderLoading={orderLoading}
                orderError={orderError}
                onUpdateQty={handleUpdateQty}
                onClearCart={handleClearCart}
                onPreviewOrder={handlePreviewOrder}
                onCancelPreview={() => {
                  setOrderPreview(null);
                  setOrderError(null);
                }}
                onAuthorizeHighValue={handleAuthorizeHighValue}
                onPlaceOrder={handlePlaceOrder}
                onOpenAddressEditor={() => {
                  setShowProfileEditor(true);
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
              />
            </aside>
          </div>
        )}
      </main>

      {/* Subtle Footer Link to Developer MCP Setup */}
      <footer className="mx-auto max-w-7xl px-4 pt-6 pb-4 sm:px-6 text-center text-xs text-ink-secondary">
        <span>Twiggy Genie · Simulated food ordering · </span>
        <Link href="/connect" className="font-semibold text-brand-primary hover:underline">
          Connect Your AI Assistant (MCP)
        </Link>
      </footer>

      {/* Mobile Floating Cart Bar */}
      {user && cart && cart.total_items > 0 && !mobileCartOpen && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-orange-200 bg-white p-3 shadow-lg lg:hidden">
          <button
            type="button"
            onClick={() => setMobileCartOpen(true)}
            className="flex w-full items-center justify-between rounded-xl bg-brand-primary px-4 py-3 text-sm font-bold text-white shadow-sm"
          >
            <span>
              {cart.total_items} {cart.total_items === 1 ? "item" : "items"} · ₹{cart.total_amount}
            </span>
            <span>View Cart &amp; Checkout →</span>
          </button>
        </div>
      )}

      {/* Mobile Cart Drawer */}
      {user && mobileCartOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Mobile Cart Drawer"
          className="fixed inset-0 z-40 flex items-end justify-center bg-black/40 lg:hidden"
          onClick={() => setMobileCartOpen(false)}
        >
          <div
            className="w-full max-w-lg max-h-[85vh] overflow-y-auto rounded-t-3xl bg-surface-bg p-3 animate-fade-in"
            onClick={(e) => e.stopPropagation()}
          >
            <CartPanel
              cart={cart}
              orderPreview={orderPreview}
              orderLoading={orderLoading}
              orderError={orderError}
              onUpdateQty={handleUpdateQty}
              onClearCart={handleClearCart}
              onPreviewOrder={handlePreviewOrder}
              onCancelPreview={() => {
                setOrderPreview(null);
                setOrderError(null);
              }}
              onAuthorizeHighValue={handleAuthorizeHighValue}
              onPlaceOrder={handlePlaceOrder}
              onOpenAddressEditor={() => {
                setShowProfileEditor(true);
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
              onCloseDrawer={() => setMobileCartOpen(false)}
            />
          </div>
        </div>
      )}
      {user && (
        <FoodMemoryPanel
          open={memoryOpen}
          onClose={() => setMemoryOpen(false)}
          onCartSync={loadCart}
          onAddSingleDish={handleAddToCart}
        />
      )}
    </div>
  );
}
