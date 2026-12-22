export const API_BASE_URL = "";

export const SUPPORTED_CITIES = [
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Hyderabad",
  "Chennai",
  "Pune",
] as const;

export const SUPPORTED_DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-Vegetarian" },
] as const;

export const CANONICAL_ALLERGENS = [
  "dairy",
  "gluten",
  "soy",
  "peanut",
  "tree_nut",
  "egg",
  "shellfish",
] as const;

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
}

export interface AddressOut {
  id: string;
  label: string;
  address_line: string;
  city: string;
  lat: number | null;
  lng: number | null;
  is_default: boolean;
  created_at: string;
}

export interface UserProfile {
  user_id: string;
  email: string | null;
  is_eval_user: boolean;
  name: string;
  city: string;
  lat: number | null;
  lng: number | null;
  diet: string;
  allergens: string[];
  unsupported_allergens: string[];
  has_unsupported_allergens: boolean;
  default_budget: number | null;
  addresses: AddressOut[];
}

export interface SignupPayload {
  email: string;
  password: string;
  name: string;
  city: string;
  diet: string;
  allergens: string[];
  default_budget: number | null;
  address_line?: string;
}

export interface ProfileUpdatePayload {
  name?: string;
  city?: string;
  diet?: string;
  allergens?: string[];
  default_budget?: number | null;
}

export interface AddressCreatePayload {
  label: string;
  address_line: string;
  city: string;
  is_default?: boolean;
}

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init.headers as Record<string, string>) || {}),
  };

  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCookie("twiggy_csrf_token");
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  let res: Response | null = null;
  const maxAttempts = 5;
  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      credentials: "include",
      headers,
    });
    if (![502, 503, 504].includes(res.status) || attempt === maxAttempts) {
      break;
    }
    await new Promise((resolve) => setTimeout(resolve, 4000));
  }

  if (!res || !res.ok) {
    const status = res?.status ?? 502;
    const statusText = res?.statusText ?? "Bad Gateway";
    let message =
      status === 502 || status === 503 || status === 504
        ? "Backend server is waking up from idle sleep (Render Free Tier). Please wait 15 seconds and try again."
        : `HTTP ${status} ${statusText}`;
    if (res) {
      try {
        const body = await res.json();
        if (typeof body?.detail === "string") {
          message = body.detail;
        } else if (body?.detail && typeof body.detail === "object" && "message" in body.detail) {
          const code = body.detail.code ? `[${body.detail.code}] ` : "";
          message = `${code}${body.detail.message}`;
        } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
          message = body.detail[0].msg;
        }
      } catch {
        // Ignore non-JSON error body
      }
    }
    throw new Error(message);
  }

  return res.json() as Promise<T>;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/api/health", { cache: "no-store" });
}

export function fetchMe(): Promise<UserProfile> {
  return apiRequest<UserProfile>("/api/auth/me", { cache: "no-store" });
}

export async function signup(payload: SignupPayload): Promise<UserProfile> {
  const data = await apiRequest<{ user: UserProfile }>("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data.user;
}

export async function login(email: string, password: string): Promise<UserProfile> {
  const data = await apiRequest<{ user: UserProfile }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  return data.user;
}

export async function logout(): Promise<void> {
  await apiRequest<{ status: string }>("/api/auth/logout", {
    method: "POST",
  });
}

export function updateProfile(payload: ProfileUpdatePayload): Promise<UserProfile> {
  return apiRequest<UserProfile>("/api/profile", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function addAddress(payload: AddressCreatePayload): Promise<AddressOut> {
  return apiRequest<AddressOut>("/api/profile/addresses", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface DishPreview {
  id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number;
}

export interface RestaurantSearchItem {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  price_band: number;
  distance_km: number;
  estimated_delivery_minutes: number;
  min_dish_price: number;
  max_dish_price: number;
  matching_dish_count: number;
  score: number;
  sample_dishes: DishPreview[];
}

export interface RestaurantSearchResponse {
  city: string;
  effective_diet: string;
  excluded_allergens: string[];
  used_city_centre_fallback: boolean;
  eta_note: string;
  allergen_disclaimer: string;
  total: number;
  limit: number;
  offset: number;
  restaurants: RestaurantSearchItem[];
}

export interface DishItem {
  id: string;
  restaurant_id: string;
  name: string;
  category: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  is_available: boolean;
  eta_minutes: number;
}

export interface MenuResponse {
  restaurant_id: string;
  restaurant_name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  distance_km: number;
  eta_note: string;
  allergen_disclaimer: string;
  effective_diet: string;
  excluded_allergens: string[];
  total: number;
  limit: number;
  offset: number;
  dishes: DishItem[];
}

export interface CartItem {
  id: string;
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
}

export interface CartState {
  id: string;
  user_id: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  availability_warning: string | null;
  compatibility_errors: Array<{ code?: string; message?: string }>;
  version: number;
  items: CartItem[];
  total_items: number;
  total_amount: number;
  budget_limit: number | null;
  remaining_budget: number | null;
  requires_high_value_confirm: boolean;
  estimated_delivery_minutes: number | null;
  eta_note: string;
  updated_at: string;
}

export function searchRestaurants(params: {
  city?: string;
  query?: string;
  cuisine?: string;
  max_price?: number;
  max_eta?: number;
}): Promise<RestaurantSearchResponse> {
  const qs = new URLSearchParams();
  if (params.city) qs.set("city", params.city);
  if (params.query) qs.set("query", params.query);
  if (params.cuisine) qs.set("cuisine", params.cuisine);
  if (params.max_price) qs.set("max_price", String(params.max_price));
  if (params.max_eta) qs.set("max_eta", String(params.max_eta));
  return apiRequest<RestaurantSearchResponse>(`/api/restaurants?${qs.toString()}`, {
    cache: "no-store",
  });
}

export function fetchMenu(restaurantId: string, query?: string): Promise<MenuResponse> {
  const qs = new URLSearchParams();
  if (query) qs.set("query", query);
  return apiRequest<MenuResponse>(
    `/api/restaurants/${encodeURIComponent(restaurantId)}/menu?${qs.toString()}`,
    { cache: "no-store" }
  );
}

export function fetchCart(): Promise<CartState> {
  return apiRequest<CartState>("/api/cart", { cache: "no-store" });
}

export function addToCart(dishId: string, quantity = 1): Promise<CartState> {
  return apiRequest<CartState>("/api/cart/items", {
    method: "POST",
    body: JSON.stringify({ dish_id: dishId, quantity }),
  });
}

export function updateCartItem(dishId: string, quantity: number): Promise<CartState> {
  return apiRequest<CartState>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: "PUT",
    body: JSON.stringify({ quantity }),
  });
}

export function removeCartItem(dishId: string): Promise<CartState> {
  return apiRequest<CartState>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: "DELETE",
  });
}

export function clearCart(): Promise<CartState> {
  return apiRequest<CartState>("/api/cart", { method: "DELETE" });
}

export interface OrderPreviewItem {
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface OrderPreview {
  confirmation_id: string;
  cart_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_city: string;
  items: OrderPreviewItem[];
  total_amount: number;
  delivery_address: string;
  estimated_delivery_minutes: number;
  eta_note: string;
  effective_budget: number | null;
  remaining_budget: number | null;
  requires_high_value_confirm: boolean;
  high_value_confirmed: boolean;
  validation_status: string;
  is_simulated: boolean;
  expires_at: string;
  created_at: string;
}

export interface OrderItem {
  id: string;
  dish_id: string;
  dish_name_snapshot: string;
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface OrderStatusEvent {
  id: string;
  status: string;
  note: string | null;
  created_at: string;
}

export interface OrderOut {
  id: string;
  user_id: string;
  restaurant_id: string;
  restaurant_name: string;
  confirmation_id: string;
  status: string;
  total_amount: number;
  eta_minutes: number;
  delivery_address: string;
  can_cancel: boolean;
  is_simulated: boolean;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  created_at: string;
  updated_at: string;
  items: OrderItem[];
  status_events: OrderStatusEvent[];
}

export function previewOrder(addressId?: string): Promise<OrderPreview> {
  return apiRequest<OrderPreview>("/api/orders/preview", {
    method: "POST",
    body: JSON.stringify(addressId ? { address_id: addressId } : {}),
  });
}

export function authorizeHighValueOrder(
  confirmationId: string
): Promise<{ confirmation_id: string; total_amount: number; high_value_confirmed: boolean }> {
  return apiRequest("/api/orders/authorize-high-value", {
    method: "POST",
    body: JSON.stringify({ confirmation_id: confirmationId }),
  });
}

export function placeOrder(confirmationId: string): Promise<OrderOut> {
  return apiRequest<OrderOut>("/api/orders/place", {
    method: "POST",
    body: JSON.stringify({ confirmation_id: confirmationId }),
  });
}

export function fetchOrders(): Promise<OrderOut[]> {
  return apiRequest<OrderOut[]>("/api/orders", { cache: "no-store" });
}

export function trackOrder(orderId: string): Promise<OrderOut> {
  return apiRequest<OrderOut>(`/api/orders/${encodeURIComponent(orderId)}`, {
    cache: "no-store",
  });
}

export function cancelOrder(orderId: string, reason?: string): Promise<OrderOut> {
  return apiRequest<OrderOut>(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: "POST",
    body: JSON.stringify(reason ? { reason } : {}),
  });
}

export interface ConversationSummary {
  id: string;
  title: string | null;
  confirmation_state: string;
  latest_order_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentMessageOut {
  id: string;
  role: string;
  content: string;
  tool_calls: Array<Record<string, unknown>> | null;
  metrics: Record<string, unknown> | null;
  created_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string | null;
  confirmation_state: string;
  pending_confirmation_id: string | null;
  constraints: Record<string, unknown>;
  latest_order_id: string | null;
  messages: AgentMessageOut[];
}

export function listConversations(): Promise<ConversationSummary[]> {
  return apiRequest<ConversationSummary[]>("/api/chat/conversations", { cache: "no-store" });
}

export function getConversation(conversationId: string): Promise<ConversationDetail> {
  return apiRequest<ConversationDetail>(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}`,
    { cache: "no-store" }
  );
}

export function deleteConversation(conversationId: string): Promise<void> {
  return apiRequest<void>(`/api/chat/conversations/${encodeURIComponent(conversationId)}`, {
    method: "DELETE",
  });
}

export async function streamGenieChat(
  params: {
    message: string;
    conversationId?: string | null;
    approvedConfirmationId?: string | null;
    signal?: AbortSignal;
  },
  onEvent: (eventType: string, data: Record<string, unknown>) => void
): Promise<void> {
  const csrf = typeof document !== "undefined" ? getCookie("twiggy_csrf_token") : null;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (csrf) {
    headers["X-CSRF-Token"] = csrf;
  }

  const res = await fetch("/api/chat/stream", {
    method: "POST",
    credentials: "include",
    headers,
    signal: params.signal,
    body: JSON.stringify({
      message: params.message,
      conversation_id: params.conversationId || null,
      approved_confirmation_id: params.approvedConfirmationId || null,
    }),
  });

  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const payload = await res.json();
      msg = payload?.detail?.message || payload?.detail || msg;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }

  if (!res.body) {
    throw new Error("Streaming response body unavailable.");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex = buffer.indexOf("\n\n");
    while (sepIndex !== -1) {
      const frame = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);
      sepIndex = buffer.indexOf("\n\n");

      let eventType = "message";
      const dataLines: string[] = [];
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length > 0) {
        try {
          const parsed = JSON.parse(dataLines.join("\n"));
          onEvent(eventType, parsed);
        } catch {
          // ignore malformed partial frame
        }
      }
    }
  }
}
