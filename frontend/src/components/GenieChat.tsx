"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  CartState,
  ComboResponse,
  ContextRecommendationResponse,
  ConversationSummary,
  GroupPlanResponse,
  OrderOut,
  OrderPreview,
  addComboToCart,
  addToCart,
  authorizeHighValueOrder,
  deleteConversation,
  fetchContextRecommendations,
  getConversation,
  listConversations,
  streamGenieChat,
} from "@/lib/api";
import { DietBadge, FoodPhoto, SpiceIndicator } from "@/components/DietBadge";
import { ComboCards, GroupPlanCards, GroupPlannerModal } from "@/components/ComboAndGroupCards";
import VoiceGenieControls, { speakGenieText, stopGenieSpeech } from "@/components/VoiceGenieControls";
import { getCuisineImage, getDishImage } from "@/lib/foodImages";

interface ToolTraceItem {
  tool: string;
  status: "running" | "ok" | "error" | "blocked";
  detail?: string;
  durationMs?: number;
}

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolTrace?: ToolTraceItem[];
  recommendations?: Array<Record<string, unknown>>;
  combo?: ComboResponse;
  groupPlan?: GroupPlanResponse;
}

interface GenieChatProps {
  cart: CartState | null;
  onCartSync: (cart?: CartState) => Promise<void> | void;
  onOrderSync: () => Promise<void> | void;
  onUpdateQty?: (dishId: string, qty: number) => Promise<void>;
  onStateChange?: (state: string, preview: OrderPreview | null) => void;
}

const SUGGESTED_PROMPTS = [
  "Find vegetarian food under ₹300",
  "Show Jain-friendly dinner options",
  "Show spicy dishes arriving within 30 minutes",
  "What is in my cart?",
  "Preview my order",
];

const CUSTOMER_ACTIVITY_LABELS: Record<string, string> = {
  search_restaurants: "Finding restaurants",
  get_menu: "Checking menu",
  add_to_cart: "Updating your cart",
  view_cart: "Checking your cart",
  preview_order: "Preparing order preview",
  place_order: "Placing your order",
  track_order: "Checking order status",
  cancel_order: "Cancelling order",
};

function FormattedMessage({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((part, idx) =>
        part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
          <strong key={idx} className="font-bold">
            {part.slice(2, -2)}
          </strong>
        ) : (
          <span key={idx}>{part}</span>
        )
      )}
    </>
  );
}

function ActivityPanel({ trace }: { trace: ToolTraceItem[] }) {
  const [expanded, setExpanded] = useState(false);

  if (trace.length === 0) return null;

  const hasRunning = trace.some((t) => t.status === "running");
  const latest = trace[trace.length - 1];
  const summaryLabel = hasRunning
    ? `${CUSTOMER_ACTIVITY_LABELS[latest.tool] || "Working"}...`
    : `${trace.length} ${trace.length === 1 ? "step" : "steps"} completed`;

  return (
    <div className="mt-1.5 max-w-[90%] rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[11px] text-ink-secondary">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-1.5">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              hasRunning ? "animate-pulse bg-brand-primary" : "bg-status-veg"
            }`}
          />
          <span className="font-medium text-ink-primary">{summaryLabel}</span>
        </div>
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="font-semibold text-brand-primary hover:underline"
        >
          {expanded ? "Hide" : "Activity"}
        </button>
      </div>

      {expanded && (
        <ul className="mt-2 space-y-1 border-t border-slate-100 pt-1.5">
          {trace.map((t, i) => (
            <li key={`${t.tool}-${i}`} className="flex items-center justify-between gap-3">
              <span className="text-ink-primary">
                {CUSTOMER_ACTIVITY_LABELS[t.tool] || t.tool}{" "}
                <code className="text-[10px] text-ink-secondary">({t.tool})</code>
              </span>
              <span
                className={
                  t.status === "ok"
                    ? "text-status-veg font-medium"
                    : t.status === "running"
                      ? "text-brand-primary font-medium"
                      : "text-status-nonveg font-medium"
                }
              >
                {t.status === "running"
                  ? "running…"
                  : t.durationMs !== undefined
                    ? `${Math.round(t.durationMs)}ms`
                    : t.status}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function GenieChat({
  cart,
  onCartSync,
  onOrderSync,
  onUpdateQty,
  onStateChange,
}: GenieChatProps) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [confirmationState, setConfirmationState] = useState<string>("BROWSING");
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [showHistoryMobile, setShowHistoryMobile] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pendingPreview, setPendingPreview] = useState<OrderPreview | null>(null);
  const [latestOrder, setLatestOrder] = useState<OrderOut | null>(null);
  const [highValueAuthorized, setHighValueAuthorized] = useState(false);
  const [voiceOutputEnabled, setVoiceOutputEnabled] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [comboBusyKey, setComboBusyKey] = useState<string | null>(null);
  const [groupModalOpen, setGroupModalOpen] = useState(false);
  const [contextRecs, setContextRecs] = useState<ContextRecommendationResponse | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    fetchContextRecommendations()
      .then((res) => setContextRecs(res))
      .catch(() => {});
  }, []);

  useEffect(() => {
    onStateChange?.(confirmationState, pendingPreview);
  }, [confirmationState, pendingPreview, onStateChange]);

  const loadConversations = useCallback(async () => {
    try {
      const list = await listConversations();
      setConversations(list);
    } catch {
      // ignore if unauthenticated
    }
  }, []);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, pendingPreview, latestOrder]);

  const openConversation = async (id: string) => {
    setErrorMsg(null);
    setPendingPreview(null);
    setLatestOrder(null);
    setShowHistoryMobile(false);
    try {
      const detail = await getConversation(id);
      setConversationId(detail.id);
      setConfirmationState(detail.confirmation_state);
      setTurns(
        detail.messages
          .filter((m) => m.role === "user" || m.role === "assistant")
          .map((m) => ({
            id: m.id,
            role: m.role as "user" | "assistant",
            content: m.content,
            toolTrace: (m.tool_calls || []).map((t) => ({
              tool: String(t.tool || "tool"),
              status: (t.status as ToolTraceItem["status"]) || "ok",
              durationMs: typeof t.duration_ms === "number" ? t.duration_ms : undefined,
              detail: t.code ? String(t.code) : undefined,
            })),
          }))
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load conversation.");
    }
  };

  const handleNewChat = () => {
    abortRef.current?.abort();
    setConversationId(null);
    setConfirmationState("BROWSING");
    setTurns([]);
    setPendingPreview(null);
    setLatestOrder(null);
    setHighValueAuthorized(false);
    setErrorMsg(null);
    setShowHistoryMobile(false);
  };

  const handleDeleteConversation = async (id: string) => {
    try {
      await deleteConversation(id);
      if (conversationId === id) {
        handleNewChat();
      }
      await loadConversations();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to delete conversation.");
    }
  };

  const sendMessage = async (
    text: string,
    opts?: {
      approvedConfirmationId?: string | null;
      action?: Record<string, unknown> | null;
      clientRequestId?: string | null;
    }
  ) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;

    setErrorMsg(null);
    setReconciling(false);
    setStreaming(true);
    const clientRequestId =
      opts?.clientRequestId ||
      (typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID()
        : `req-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    const userTurnId = `u-${Date.now()}`;
    const assistantTurnId = `a-${Date.now() + 1}`;
    setTurns((prev) => [
      ...prev,
      { id: userTurnId, role: "user", content: trimmed },
      { id: assistantTurnId, role: "assistant", content: "", toolTrace: [] },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamGenieChat(
        {
          message: trimmed,
          conversationId,
          approvedConfirmationId: opts?.approvedConfirmationId || null,
          clientRequestId,
          action: opts?.action || null,
          signal: controller.signal,
        },
        (eventType, data) => {
          if (eventType === "conversation_started") {
            if (typeof data.conversation_id === "string") {
              setConversationId(data.conversation_id);
            }
            if (typeof data.confirmation_state === "string") {
              setConfirmationState(data.confirmation_state);
            }
          } else if (eventType === "assistant_text_delta") {
            const delta = String(data.delta || "");
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId ? { ...t, content: t.content + delta } : t
              )
            );
          } else if (eventType === "tool_started") {
            const tool = String(data.tool || "");
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId
                  ? {
                      ...t,
                      toolTrace: [...(t.toolTrace || []), { tool, status: "running" }],
                    }
                  : t
              )
            );
          } else if (eventType === "tool_completed") {
            const tool = String(data.tool || "");
            const durationMs =
              typeof data.duration_ms === "number" ? data.duration_ms : undefined;
            setTurns((prev) =>
              prev.map((t) => {
                if (t.id !== assistantTurnId) return t;
                const trace = [...(t.toolTrace || [])];
                const idx = trace.findIndex((x) => x.tool === tool && x.status === "running");
                if (idx >= 0) {
                  trace[idx] = { ...trace[idx], status: "ok", durationMs };
                } else {
                  trace.push({ tool, status: "ok", durationMs });
                }
                return { ...t, toolTrace: trace };
              })
            );
          } else if (eventType === "tool_failed") {
            const tool = String(data.tool || "");
            const detail = `${data.code || "ERROR"}: ${data.message || ""}`;
            setTurns((prev) =>
              prev.map((t) => {
                if (t.id !== assistantTurnId) return t;
                const trace = [...(t.toolTrace || [])];
                const idx = trace.findIndex((x) => x.tool === tool && x.status === "running");
                if (idx >= 0) {
                  trace[idx] = { ...trace[idx], status: "error", detail };
                } else {
                  trace.push({ tool, status: "blocked", detail });
                }
                return { ...t, toolTrace: trace };
              })
            );
          } else if (eventType === "combo_options") {
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId ? { ...t, combo: data as unknown as ComboResponse } : t
              )
            );
          } else if (eventType === "group_plan") {
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId ? { ...t, groupPlan: data as unknown as GroupPlanResponse } : t
              )
            );
          } else if (eventType === "recommendations") {
            const rests = Array.isArray(data.restaurants)
              ? (data.restaurants as Array<Record<string, unknown>>)
              : [];
            if (rests.length > 0) {
              setTurns((prev) =>
                prev.map((t) =>
                  t.id === assistantTurnId ? { ...t, recommendations: rests } : t
                )
              );
            }
          } else if (eventType === "cart_updated") {
            void onCartSync();
            setPendingPreview(null);
          } else if (
            eventType === "order_preview" ||
            eventType === "confirmation_required" ||
            eventType === "high_value_confirmation_required"
          ) {
            if (data.confirmation_id && Array.isArray(data.items)) {
              setPendingPreview(data as unknown as OrderPreview);
              setHighValueAuthorized(Boolean(data.high_value_confirmed));
            }
          } else if (eventType === "order_placed") {
            setPendingPreview(null);
            setLatestOrder(data as unknown as OrderOut);
            setConfirmationState("ORDER_PLACED");
            void onCartSync();
            void onOrderSync();
          } else if (eventType === "order_status_updated") {
            setLatestOrder(data as unknown as OrderOut);
            void onOrderSync();
          } else if (eventType === "error") {
            setErrorMsg(String(data.message || "Genie encountered an error."));
          } else if (eventType === "done") {
            if (typeof data.confirmation_state === "string") {
              setConfirmationState(data.confirmation_state);
            }
            const finalText = String(data.final_text || "");
            if (finalText) {
              setTurns((prev) =>
                prev.map((t) =>
                  t.id === assistantTurnId && !t.content ? { ...t, content: finalText } : t
                )
              );
              if (voiceOutputEnabled) {
                speakGenieText(finalText, "auto", setIsSpeaking);
              }
            }
          }
        }
      );
      await loadConversations();
    } catch (err) {
      if ((err as Error)?.name !== "AbortError") {
        const msg = err instanceof Error ? err.message : "Streaming failed.";
        setReconciling(true);
        try {
          await Promise.all([onCartSync(), onOrderSync()]);
        } catch {
          // ignore reconciliation errors
        } finally {
          setReconciling(false);
        }
        setErrorMsg(`${msg} Cart and order state reconciled.`);
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const val = input;
    setInput("");
    void sendMessage(val);
  };

  const handleQuickAddDish = async (dishId: string) => {
    setErrorMsg(null);
    try {
      const updated = await addToCart(dishId, 1);
      await onCartSync(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not add dish to cart.");
    }
  };

  const handleAddCombo = async (
    items: Array<{ dish_id: string; quantity: number }>,
    key: string,
    replaceCart = false
  ) => {
    if (comboBusyKey !== null) return;
    setErrorMsg(null);
    setComboBusyKey(key);
    try {
      const updated = await addComboToCart({
        items,
        replace_cart: replaceCart,
        client_request_id: `combo_${key}_${Date.now()}`,
      });
      await onCartSync(updated);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not add combo to cart.";
      if (!replaceCart && msg.toLowerCase().includes("currently has items from")) {
        if (window.confirm(`${msg}\n\nReplace your current cart with this selection?`)) {
          try {
            const replaced = await addComboToCart({
              items,
              replace_cart: true,
              client_request_id: `combo_rep_${key}_${Date.now()}`,
            });
            await onCartSync(replaced);
            return;
          } catch (e2) {
            setErrorMsg(e2 instanceof Error ? e2.message : "Could not replace cart.");
            return;
          }
        }
      }
      setErrorMsg(msg);
    } finally {
      setComboBusyKey(null);
    }
  };

  const handleAuthorizeHighValue = async () => {
    if (!pendingPreview) return;
    setErrorMsg(null);
    try {
      await authorizeHighValueOrder(pendingPreview.confirmation_id);
      setHighValueAuthorized(true);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "High-value authorization failed.");
    }
  };

  const handleConfirmPlaceOrder = () => {
    if (!pendingPreview) return;
    void sendMessage("Yes, confirm and place the order.", {
      approvedConfirmationId: pendingPreview.confirmation_id,
      action: {
        type: "place_order",
        confirmation_id: pendingPreview.confirmation_id,
      },
    });
  };

  const getDishQty = (dishId: string): number => {
    const item = cart?.items.find((i) => i.dish_id === dishId);
    return item ? item.quantity : 0;
  };

  return (
    <section
      aria-label="Order with Twiggy Genie"
      className="rounded-2xl border border-orange-200 bg-white shadow-sm overflow-hidden"
    >
      {/* Clean Consumer Chat Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-orange-100 bg-brand-light/70 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-brand-primary text-xs font-extrabold text-white shadow-sm">
            TG
          </span>
          <div>
            <h2 className="text-sm font-bold text-ink-primary">Ask Genie</h2>
            <p className="text-[11px] text-ink-secondary">
              Your personal food ordering assistant
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowHistoryMobile((prev) => !prev)}
            className="lg:hidden rounded-xl border border-orange-200 bg-white px-3 py-1.5 text-xs font-semibold text-ink-primary hover:bg-orange-50"
          >
            {showHistoryMobile ? "Hide Chats" : `Chats (${conversations.length})`}
          </button>
          <button
            type="button"
            onClick={() => setGroupModalOpen(true)}
            className="rounded-xl border border-orange-200 bg-white px-3 py-1.5 text-xs font-bold text-ink-primary hover:bg-orange-50 transition"
          >
            Group Order
          </button>
          <button
            type="button"
            onClick={handleNewChat}
            className="rounded-xl border border-orange-200 bg-white px-3 py-1.5 text-xs font-bold text-brand-primary hover:bg-orange-50 transition"
          >
            + New Chat
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4">
        {/* Conversation history sidebar */}
        <aside
          aria-label="Conversation history"
          className={`${
            showHistoryMobile ? "block" : "hidden lg:block"
          } border-b lg:border-b-0 lg:border-r border-slate-100 bg-surface-bg/60 p-3 max-h-[260px] lg:max-h-[520px] overflow-y-auto thin-scrollbar`}
        >
          <p className="text-[11px] font-bold uppercase tracking-wider text-ink-secondary mb-2 px-1">
            Recent Chats
          </p>
          {conversations.length === 0 ? (
            <p className="px-1 text-xs text-ink-secondary">No saved chats yet.</p>
          ) : (
            <ul className="space-y-1">
              {conversations.map((c) => (
                <li key={c.id} className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => void openConversation(c.id)}
                    className={`flex-1 truncate rounded-xl px-2.5 py-2 text-left text-xs transition ${
                      c.id === conversationId
                        ? "bg-brand-light font-bold text-brand-primary border border-orange-200"
                        : "hover:bg-white text-ink-primary"
                    }`}
                  >
                    {c.title || "Genie Chat"}
                  </button>
                  <button
                    type="button"
                    aria-label="Delete conversation"
                    onClick={() => void handleDeleteConversation(c.id)}
                    className="rounded-lg px-2 py-1.5 text-xs text-slate-400 hover:bg-red-50 hover:text-status-nonveg transition"
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        {/* Main chat stream + sticky composer */}
        <div className="lg:col-span-3 flex flex-col h-[500px] sm:h-[520px]">
          <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-surface-bg/40 thin-scrollbar">
            {turns.length === 0 && (
              <div className="rounded-2xl border border-dashed border-orange-200 bg-white p-5 text-center space-y-3.5 animate-fade-in">
                <div>
                  <p className="text-sm font-bold text-ink-primary">
                    What are you craving today?
                  </p>
                  <p className="mt-1 text-xs text-ink-secondary">
                    Ask in English, Hindi, or Hinglish — your diet, allergens &amp; budget are applied automatically.
                  </p>
                  {contextRecs && (
                    <p className="mt-1.5 inline-block rounded-full bg-brand-light px-3 py-0.5 text-[11px] font-medium text-brand-primary">
                      {contextRecs.context_note}
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap justify-center gap-2">
                  {(contextRecs?.suggested_prompts.length
                    ? [...contextRecs.suggested_prompts, ...SUGGESTED_PROMPTS.slice(0, 2)]
                    : SUGGESTED_PROMPTS
                  ).map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => void sendMessage(p)}
                      className="rounded-full border border-orange-200 bg-brand-light/80 px-3.5 py-1.5 text-xs font-semibold text-brand-hover hover:bg-brand-light transition"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {turns.map((turn) => (
              <div
                key={turn.id}
                className={`flex flex-col animate-fade-in ${
                  turn.role === "user" ? "items-end" : "items-start"
                }`}
              >
                <div
                  className={`max-w-[90%] sm:max-w-[82%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
                    turn.role === "user"
                      ? "bg-brand-primary text-white shadow-sm"
                      : "bg-white border border-slate-200 text-ink-primary shadow-sm"
                  }`}
                >
                  {turn.content ? (
                    <FormattedMessage text={turn.content} />
                  ) : (
                    streaming && turn.role === "assistant" ? (
                      <span className="inline-flex items-center gap-1.5 text-ink-secondary">
                        <span className="h-2 w-2 animate-pulse rounded-full bg-brand-primary" />
                        Finding safe options for you...
                      </span>
                    ) : (
                      ""
                    )
                  )}
                </div>

                {/* Expandable Customer-Readable Activity Panel */}
                {turn.toolTrace && turn.toolTrace.length > 0 && (
                  <ActivityPanel trace={turn.toolTrace} />
                )}

                {/* Phase 7B Smart Combo Cards */}
                {turn.combo && (
                  <div className="w-full max-w-[95%]">
                    <ComboCards
                      combo={turn.combo}
                      onAddCombo={handleAddCombo}
                      busyKey={comboBusyKey}
                    />
                  </div>
                )}

                {/* Phase 7C Group Meal Plan Cards */}
                {turn.groupPlan && (
                  <div className="w-full max-w-[95%]">
                    <GroupPlanCards
                      groupPlan={turn.groupPlan}
                      onAddPlan={handleAddCombo}
                      busyKey={comboBusyKey}
                    />
                  </div>
                )}

                {/* Interactive Food Recommendations with Real Photos */}
                {turn.recommendations && turn.recommendations.length > 0 && (
                  <div className="mt-2.5 grid grid-cols-1 sm:grid-cols-2 gap-2.5 w-full max-w-[95%]">
                    {turn.recommendations.slice(0, 4).map((rest) => {
                      const dishes = Array.isArray(rest.matching_dishes)
                        ? (rest.matching_dishes as Array<Record<string, unknown>>)
                        : [];
                      const restCuisine = typeof rest.cuisine === "string" ? rest.cuisine : "";
                      const restPhoto = getCuisineImage(restCuisine);
                      return (
                        <div
                          key={String(rest.restaurant_id)}
                          className="rounded-2xl border border-slate-200 bg-white p-3 text-xs space-y-2.5 shadow-sm"
                        >
                          <div className="flex items-start justify-between gap-2.5">
                            <div className="flex items-center gap-2.5 min-w-0">
                              <FoodPhoto
                                src={restPhoto.src}
                                alt={restPhoto.alt}
                                className="h-11 w-11 rounded-lg"
                              />
                              <div className="min-w-0">
                                <span className="block truncate font-bold text-ink-primary">
                                  {String(rest.name)}
                                </span>
                                {restCuisine ? (
                                  <span className="text-[11px] text-ink-secondary">
                                    {restCuisine}
                                  </span>
                                ) : null}
                              </div>
                            </div>
                            <span className="shrink-0 rounded-lg bg-emerald-50 px-2 py-0.5 text-[11px] font-bold text-status-veg border border-emerald-200">
                              ★ {String(rest.rating)} · {String(rest.estimated_delivery_minutes)}m
                            </span>
                          </div>

                          <div className="space-y-2">
                            {dishes.slice(0, 2).map((d) => {
                              const dishId = String(d.dish_id);
                              const dishName = String(d.name);
                              const qty = getDishQty(dishId);
                              const vegType = typeof d.veg_type === "string" ? d.veg_type : "veg";
                              const jain = Boolean(d.jain_friendly);
                              const spice =
                                typeof d.spice_level === "number" ? d.spice_level : null;
                              const allergens = Array.isArray(d.allergens)
                                ? (d.allergens as string[])
                                : [];
                              const photo = getDishImage({
                                name: dishName,
                                vegType,
                                jainFriendly: jain,
                                cuisine: restCuisine,
                              });

                              return (
                                <div
                                  key={dishId}
                                  className="flex items-center gap-2.5 border-t border-slate-100 pt-2"
                                >
                                  <FoodPhoto
                                    src={photo.src}
                                    alt={photo.alt}
                                    className="h-14 w-14 rounded-lg"
                                  />
                                  <div className="min-w-0 flex-1 space-y-0.5">
                                    <div className="flex items-center justify-between gap-1">
                                      <span className="truncate font-semibold text-ink-primary">
                                        {dishName}
                                      </span>
                                      <span className="shrink-0 font-bold text-ink-primary">
                                        ₹{String(d.price)}
                                      </span>
                                    </div>
                                    <div className="flex flex-wrap items-center gap-2">
                                      <DietBadge vegType={vegType} jain={jain} />
                                      {spice !== null && <SpiceIndicator level={spice} />}
                                    </div>
                                    {allergens.length > 0 && (
                                      <p className="text-[10px] text-ink-secondary truncate">
                                        Contains: {allergens.join(", ")}
                                      </p>
                                    )}
                                  </div>

                                  {qty > 0 && onUpdateQty ? (
                                    <div className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-brand-primary bg-brand-light px-1 py-0.5">
                                      <button
                                        type="button"
                                        aria-label={`Decrease ${dishName}`}
                                        onClick={() => void onUpdateQty(dishId, qty - 1)}
                                        className="h-5 w-5 rounded bg-white text-[11px] font-bold text-brand-primary"
                                      >
                                        -
                                      </button>
                                      <span className="w-4 text-center text-[11px] font-bold text-brand-primary">
                                        {qty}
                                      </span>
                                      <button
                                        type="button"
                                        aria-label={`Increase ${dishName}`}
                                        onClick={() => void onUpdateQty(dishId, qty + 1)}
                                        className="h-5 w-5 rounded bg-brand-primary text-[11px] font-bold text-white"
                                      >
                                        +
                                      </button>
                                    </div>
                                  ) : (
                                    <button
                                      type="button"
                                      onClick={() => void handleQuickAddDish(dishId)}
                                      className="shrink-0 rounded-lg border border-brand-primary bg-white px-2.5 py-1.5 text-[11px] font-bold text-brand-primary hover:bg-brand-primary hover:text-white transition"
                                    >
                                      ADD
                                    </button>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            ))}

            {/* Bound Order Preview inside Chat */}
            {pendingPreview && (
              <div className="rounded-2xl border-2 border-brand-primary bg-brand-light/40 p-4 text-xs space-y-2.5 animate-fade-in">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-ink-primary">
                    Simulated Order Preview · {pendingPreview.restaurant_name}
                  </span>
                  <span className="text-sm font-extrabold text-brand-primary">
                    ₹{pendingPreview.total_amount}
                  </span>
                </div>
                <p className="text-ink-secondary">
                  Deliver to: <strong className="text-ink-primary">{pendingPreview.delivery_address}</strong> · ETA:{" "}
                  <strong className="text-ink-primary">{pendingPreview.estimated_delivery_minutes} mins</strong>
                </p>
                <ul className="space-y-1 rounded-xl bg-white p-2.5 border border-orange-100 text-ink-primary">
                  {pendingPreview.items.map((it) => (
                    <li key={it.dish_id} className="flex justify-between">
                      <span>
                        {it.quantity} × {it.dish_name}
                      </span>
                      <span className="font-semibold">₹{it.line_total}</span>
                    </li>
                  ))}
                </ul>

                {pendingPreview.requires_high_value_confirm && !highValueAuthorized && (
                  <div className="rounded-xl border border-red-200 bg-red-50 p-2.5 space-y-2">
                    <p className="font-semibold text-status-nonveg">
                      High-Value Order (&gt; ₹2,000): Additional explicit browser authorization required.
                    </p>
                    <button
                      type="button"
                      onClick={() => void handleAuthorizeHighValue()}
                      className="rounded-xl bg-status-nonveg px-3.5 py-1.5 text-xs font-bold text-white"
                    >
                      Authorize High-Value Order (₹{pendingPreview.total_amount})
                    </button>
                  </div>
                )}

                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    type="button"
                    disabled={
                      streaming ||
                      (pendingPreview.requires_high_value_confirm && !highValueAuthorized)
                    }
                    onClick={handleConfirmPlaceOrder}
                    className="rounded-xl bg-status-veg px-4 py-2 text-xs font-bold text-white hover:opacity-95 disabled:opacity-50 transition"
                  >
                    Confirm &amp; Place Simulated Order
                  </button>
                  <button
                    type="button"
                    onClick={() => setPendingPreview(null)}
                    className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-ink-primary hover:bg-surface-bg"
                  >
                    Edit Cart
                  </button>
                </div>
              </div>
            )}

            {latestOrder && (
              <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-3.5 text-xs space-y-1 animate-fade-in">
                <p className="font-bold text-status-veg">
                  Simulated Order {latestOrder.status}: {latestOrder.restaurant_name} (₹
                  {latestOrder.total_amount})
                </p>
                <p className="text-ink-secondary font-mono text-[11px]">
                  Order ID: {latestOrder.id}
                </p>
              </div>
            )}

            {reconciling && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-800">
                Reconciling cart and order state...
              </div>
            )}

            {errorMsg && (
              <div
                role="alert"
                className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2 text-xs text-status-nonveg"
              >
                {errorMsg}
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Sticky Message Composer with Multilingual Voice Genie */}
          <form
            onSubmit={handleSubmit}
            className="sticky bottom-0 border-t border-slate-200 bg-white p-3"
          >
            <VoiceGenieControls
              onTranscriptReady={(text) => setInput(text)}
              voiceOutputEnabled={voiceOutputEnabled}
              onToggleVoiceOutput={(enabled) => {
                setVoiceOutputEnabled(enabled);
                if (!enabled) stopGenieSpeech(setIsSpeaking);
              }}
              isSpeaking={isSpeaking}
              onStopSpeaking={() => stopGenieSpeech(setIsSpeaking)}
              disabled={streaming}
            />
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask Genie: e.g. 'Complete Jain dinner under ₹350' or speak in EN/HI/Hinglish"
                aria-label="Genie chat prompt"
                className="flex-1 rounded-xl border border-slate-300 bg-surface-bg px-3.5 py-2.5 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
              />
              {streaming ? (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="rounded-xl bg-status-nonveg px-4 py-2.5 text-sm font-bold text-white hover:opacity-95"
                >
                  Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!input.trim()}
                  className="rounded-xl bg-brand-primary px-5 py-2.5 text-sm font-bold text-white hover:bg-brand-hover disabled:opacity-50 transition"
                >
                  Send
                </button>
              )}
            </div>
          </form>
        </div>
      </div>
      <GroupPlannerModal
        open={groupModalOpen}
        onClose={() => setGroupModalOpen(false)}
        onPlanGenerated={(res) => {
          setTurns((prev) => [
            ...prev,
            {
              id: `gp-${Date.now()}`,
              role: "assistant",
              content:
                res.feasible && res.plans[0]
                  ? `Planned a group meal for ${res.people_count} from **${res.plans[0].restaurant_name}** (Total ₹${res.plans[0].total_price}).`
                  : res.impossible_reason || "Could not generate a group plan.",
              groupPlan: res,
            },
          ]);
        }}
      />
    </section>
  );
}
