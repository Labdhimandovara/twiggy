"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  CartState,
  ConversationSummary,
  OrderOut,
  OrderPreview,
  addToCart,
  authorizeHighValueOrder,
  deleteConversation,
  getConversation,
  listConversations,
  streamGenieChat,
} from "@/lib/api";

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
}

interface GenieChatProps {
  onCartSync: (cart?: CartState) => Promise<void> | void;
  onOrderSync: () => Promise<void> | void;
}

const SUGGESTED_PROMPTS = [
  "Find vegetarian food under ₹300",
  "Show spicy dishes arriving within 30 minutes",
  "What is in my cart?",
  "Preview my order",
];

export default function GenieChat({ onCartSync, onOrderSync }: GenieChatProps) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [confirmationState, setConfirmationState] = useState<string>("BROWSING");
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pendingPreview, setPendingPreview] = useState<OrderPreview | null>(null);
  const [latestOrder, setLatestOrder] = useState<OrderOut | null>(null);
  const [highValueAuthorized, setHighValueAuthorized] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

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
    opts?: { approvedConfirmationId?: string | null }
  ) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;

    setErrorMsg(null);
    setStreaming(true);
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
            }
          }
        }
      );
      await loadConversations();
    } catch (err) {
      if ((err as Error)?.name !== "AbortError") {
        setErrorMsg(err instanceof Error ? err.message : "Streaming failed.");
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
    try {
      const updated = await addToCart(dishId, 1);
      await onCartSync(updated);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not add dish to cart.");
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
    });
  };

  return (
    <section
      aria-label="Twiggy Genie Assistant"
      className="rounded-2xl border border-orange-200 bg-white shadow-sm overflow-hidden"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-orange-100 bg-brand-light px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-brand-primary text-xs font-bold text-white">
            G
          </span>
          <div>
            <h2 className="text-sm font-bold text-ink-primary">Twiggy Genie Chat</h2>
            <p className="text-[11px] text-ink-secondary">
              Powered by Gemini + LangGraph via official <code>/mcp</code> tools · State:{" "}
              <span className="font-semibold text-brand-primary">{confirmationState}</span>
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleNewChat}
            className="rounded-lg border border-orange-200 bg-white px-2.5 py-1 text-xs font-semibold text-ink-primary hover:bg-orange-50"
          >
            + New Chat
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4">
        {/* Conversation history sidebar */}
        <aside className="border-b lg:border-b-0 lg:border-r border-slate-100 bg-slate-50/60 p-3 max-h-[420px] overflow-y-auto">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-secondary mb-2">
            Recent Chats
          </p>
          {conversations.length === 0 ? (
            <p className="text-xs text-ink-secondary">No saved chats yet.</p>
          ) : (
            <ul className="space-y-1.5">
              {conversations.map((c) => (
                <li key={c.id} className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => void openConversation(c.id)}
                    className={`flex-1 truncate rounded-lg px-2 py-1.5 text-left text-xs ${
                      c.id === conversationId
                        ? "bg-brand-light font-semibold text-brand-primary border border-orange-200"
                        : "hover:bg-white text-ink-primary"
                    }`}
                  >
                    {c.title || "Genie Chat"}
                  </button>
                  <button
                    type="button"
                    aria-label="Delete conversation"
                    onClick={() => void handleDeleteConversation(c.id)}
                    className="rounded px-1.5 py-1 text-[11px] text-slate-400 hover:text-status-nonveg"
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        {/* Main chat stream */}
        <div className="lg:col-span-3 flex flex-col h-[460px]">
          <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-surface-bg/40">
            {turns.length === 0 && (
              <div className="rounded-xl border border-dashed border-orange-200 bg-white p-4 text-center space-y-3">
                <p className="text-sm font-semibold text-ink-primary">
                  Ask Genie in English, Hindi, or Hinglish!
                </p>
                <div className="flex flex-wrap justify-center gap-2">
                  {SUGGESTED_PROMPTS.map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => void sendMessage(p)}
                      className="rounded-full border border-orange-200 bg-brand-light px-3 py-1 text-xs font-medium text-brand-primary hover:bg-orange-100"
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
                className={`flex flex-col ${
                  turn.role === "user" ? "items-end" : "items-start"
                }`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm whitespace-pre-wrap ${
                    turn.role === "user"
                      ? "bg-brand-primary text-white"
                      : "bg-white border border-slate-200 text-ink-primary shadow-sm"
                  }`}
                >
                  {turn.content || (streaming && turn.role === "assistant" ? "Thinking..." : "")}
                </div>

                {turn.toolTrace && turn.toolTrace.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1.5 max-w-[85%]">
                    {turn.toolTrace.map((t, i) => (
                      <span
                        key={`${t.tool}-${i}`}
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium border ${
                          t.status === "ok"
                            ? "bg-emerald-50 text-status-veg border-emerald-200"
                            : t.status === "running"
                            ? "bg-orange-50 text-brand-primary border-orange-200"
                            : "bg-red-50 text-status-nonveg border-red-200"
                        }`}
                      >
                        MCP: {t.tool}
                        {t.durationMs !== undefined ? ` (${Math.round(t.durationMs)}ms)` : ""}
                        {t.status === "running" ? "…" : ""}
                      </span>
                    ))}
                  </div>
                )}

                {turn.recommendations && turn.recommendations.length > 0 && (
                  <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-2 w-full max-w-[92%]">
                    {turn.recommendations.slice(0, 4).map((rest) => {
                      const dishes = Array.isArray(rest.matching_dishes)
                        ? (rest.matching_dishes as Array<Record<string, unknown>>)
                        : [];
                      return (
                        <div
                          key={String(rest.restaurant_id)}
                          className="rounded-xl border border-slate-200 bg-white p-2.5 text-xs space-y-1.5"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-bold text-ink-primary">
                              {String(rest.name)}
                            </span>
                            <span className="text-[11px] font-semibold text-brand-primary">
                              ★ {String(rest.rating)} · {String(rest.estimated_delivery_minutes)}m
                            </span>
                          </div>
                          {dishes.slice(0, 2).map((d) => (
                            <div
                              key={String(d.dish_id)}
                              className="flex items-center justify-between gap-2 border-t border-slate-100 pt-1"
                            >
                              <div className="truncate">
                                <span className="font-medium text-ink-primary">
                                  {String(d.name)}
                                </span>{" "}
                                <span className="text-ink-secondary">₹{String(d.price)}</span>
                              </div>
                              <button
                                type="button"
                                onClick={() => void handleQuickAddDish(String(d.dish_id))}
                                className="shrink-0 rounded bg-brand-primary px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-brand-hover"
                              >
                                + Add
                              </button>
                            </div>
                          ))}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            ))}

            {pendingPreview && (
              <div className="rounded-xl border-2 border-brand-primary bg-brand-light/40 p-3.5 text-xs space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-ink-primary">
                    Order Preview (Simulated) · {pendingPreview.restaurant_name}
                  </span>
                  <span className="font-bold text-brand-primary">
                    Total: ₹{pendingPreview.total_amount}
                  </span>
                </div>
                <p className="text-ink-secondary">
                  Deliver to: {pendingPreview.delivery_address} · ETA:{" "}
                  {pendingPreview.estimated_delivery_minutes} mins
                </p>
                <ul className="space-y-0.5 text-ink-primary">
                  {pendingPreview.items.map((it) => (
                    <li key={it.dish_id}>
                      {it.quantity} × {it.dish_name} = ₹{it.line_total}
                    </li>
                  ))}
                </ul>
                {pendingPreview.requires_high_value_confirm && !highValueAuthorized && (
                  <div className="rounded-lg border border-red-200 bg-red-50 p-2 space-y-1.5">
                    <p className="font-semibold text-status-nonveg">
                      High-Value Order (&gt; ₹2,000): Additional explicit browser authorization required.
                    </p>
                    <button
                      type="button"
                      onClick={() => void handleAuthorizeHighValue()}
                      className="rounded-lg bg-status-nonveg px-3 py-1 text-xs font-semibold text-white"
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
                    className="rounded-lg bg-status-veg px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                  >
                    Confirm &amp; Place Order
                  </button>
                  <button
                    type="button"
                    onClick={() => setPendingPreview(null)}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-ink-primary"
                  >
                    Edit Cart
                  </button>
                </div>
              </div>
            )}

            {latestOrder && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs space-y-1">
                <p className="font-bold text-status-veg">
                  Simulated Order {latestOrder.status}: {latestOrder.restaurant_name} (₹
                  {latestOrder.total_amount})
                </p>
                <p className="text-ink-secondary">Order ID: {latestOrder.id}</p>
              </div>
            )}

            {errorMsg && (
              <div
                role="alert"
                className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-status-nonveg"
              >
                {errorMsg}
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <form
            onSubmit={handleSubmit}
            className="border-t border-slate-200 bg-white p-3 flex items-center gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask Genie: e.g. 'Find Jain food under ₹300' or 'Place my order'"
              aria-label="Genie chat prompt"
              className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-sm focus:border-brand-primary focus:outline-none"
            />
            {streaming ? (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="rounded-xl bg-status-nonveg px-4 py-2 text-sm font-semibold text-white"
              >
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                className="rounded-xl bg-brand-primary px-4 py-2 text-sm font-semibold text-white hover:bg-brand-hover disabled:opacity-50"
              >
                Send
              </button>
            )}
          </form>
        </div>
      </div>
    </section>
  );
}
