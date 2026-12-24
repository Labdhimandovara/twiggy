"use client";

import { FormEvent } from "react";
import {
  CANONICAL_ALLERGENS,
  SUPPORTED_CITIES,
  SUPPORTED_DIETS,
  UserProfile,
} from "@/lib/api";

interface AuthOnboardingProps {
  user: UserProfile | null;
  authLoading: boolean;
  authMode: "login" | "signup";
  setAuthMode: (m: "login" | "signup") => void;
  submitting: boolean;
  formError: string | null;
  formSuccess: string | null;
  email: string;
  setEmail: (v: string) => void;
  password: string;
  setPassword: (v: string) => void;
  name: string;
  setName: (v: string) => void;
  city: string;
  setCity: (v: string) => void;
  diet: string;
  setDiet: (v: string) => void;
  selectedAllergens: string[];
  toggleAllergen: (a: string) => void;
  extraAllergens: string;
  setExtraAllergens: (v: string) => void;
  budget: string;
  setBudget: (v: string) => void;
  addressLine: string;
  setAddressLine: (v: string) => void;
  newAddrLabel: string;
  setNewAddrLabel: (v: string) => void;
  newAddrLine: string;
  setNewAddrLine: (v: string) => void;
  onAuthSubmit: (e: FormEvent) => Promise<void>;
  onProfileUpdate: (e: FormEvent) => Promise<void>;
  onAddAddress: (e: FormEvent) => Promise<void>;
  onLogout: () => Promise<void>;
  onCloseProfile?: () => void;
}

export default function AuthOnboarding({
  user,
  authLoading,
  authMode,
  setAuthMode,
  submitting,
  formError,
  formSuccess,
  email,
  setEmail,
  password,
  setPassword,
  name,
  setName,
  city,
  setCity,
  diet,
  setDiet,
  selectedAllergens,
  toggleAllergen,
  extraAllergens,
  setExtraAllergens,
  budget,
  setBudget,
  addressLine,
  setAddressLine,
  newAddrLabel,
  setNewAddrLabel,
  newAddrLine,
  setNewAddrLine,
  onAuthSubmit,
  onProfileUpdate,
  onAddAddress,
  onLogout,
  onCloseProfile,
}: AuthOnboardingProps) {
  if (authLoading) {
    return (
      <section className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="flex items-center gap-3">
          <span className="h-3 w-3 animate-pulse rounded-full bg-brand-primary" />
          <p className="text-sm font-medium text-ink-secondary">Checking your Twiggy Genie session...</p>
        </div>
      </section>
    );
  }

  if (user) {
    return (
      <section
        aria-label="Profile and Safety Preferences"
        className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-sm animate-fade-in"
      >
        {formError && (
          <div role="alert" className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-status-nonveg">
            {formError}
          </div>
        )}
        {formSuccess && (
          <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-status-veg">
            {formSuccess}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
          <div>
            <h2 className="text-lg font-bold text-ink-primary">
              Profile, Delivery &amp; Safety Preferences
            </h2>
            <p className="text-xs text-ink-secondary">
              Signed in as <strong className="text-ink-primary">{user.email}</strong>
            </p>
          </div>
          <div className="flex items-center gap-2">
            {onCloseProfile && (
              <button
                type="button"
                onClick={onCloseProfile}
                className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-ink-primary hover:bg-surface-bg"
              >
                Done
              </button>
            )}
            <button
              type="button"
              onClick={() => void onLogout()}
              className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-ink-secondary hover:border-status-nonveg hover:text-status-nonveg transition"
            >
              Sign out
            </button>
          </div>
        </div>

        {user.has_unsupported_allergens && (
          <div className="mt-4 rounded-xl border border-amber-300 bg-brand-light px-4 py-2.5 text-xs text-ink-primary">
            <strong className="text-brand-hover">Safety notice:</strong> Your profile includes allergen(s) not tracked in the dataset (
            <code>{user.unsupported_allergens.join(", ")}</code>). Ordering fails closed when safety cannot be verified.
          </div>
        )}

        <form onSubmit={(e) => void onProfileUpdate(e)} className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor="pref-name" className="block text-xs font-medium text-ink-secondary">
              Name
            </label>
            <input
              id="pref-name"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="pref-city" className="block text-xs font-medium text-ink-secondary">
              City
            </label>
            <select
              id="pref-city"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            >
              {SUPPORTED_CITIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="pref-diet" className="block text-xs font-medium text-ink-secondary">
              Dietary Preference
            </label>
            <select
              id="pref-diet"
              value={diet}
              onChange={(e) => setDiet(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            >
              {SUPPORTED_DIETS.map((d) => (
                <option key={d.value} value={d.value}>{d.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="pref-budget" className="block text-xs font-medium text-ink-secondary">
              Default Budget (₹)
            </label>
            <input
              id="pref-budget"
              type="number"
              min={1}
              placeholder="e.g. 500"
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2 lg:col-span-4">
            <span className="block text-xs font-medium text-ink-secondary">Allergen Exclusions</span>
            <div className="mt-2 flex flex-wrap gap-2">
              {CANONICAL_ALLERGENS.map((a) => (
                <label
                  key={a}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                    selectedAllergens.includes(a)
                      ? "border-brand-primary bg-brand-light text-brand-hover"
                      : "border-slate-200 bg-surface-bg text-ink-secondary hover:border-slate-300"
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
            <label htmlFor="pref-extra-allergens" className="block text-xs font-medium text-ink-secondary">
              Other Allergens (comma-separated, e.g. fish)
            </label>
            <input
              id="pref-extra-allergens"
              type="text"
              placeholder="e.g. fish"
              value={extraAllergens}
              onChange={(e) => setExtraAllergens(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex items-end justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-xl bg-brand-primary px-5 py-2.5 text-sm font-bold text-white transition hover:bg-brand-hover disabled:opacity-50"
            >
              {submitting ? "Saving..." : "Save Preferences"}
            </button>
          </div>
        </form>

        {/* Saved Addresses */}
        <div className="mt-6 border-t border-slate-100 pt-5">
          <h3 className="text-sm font-bold text-ink-primary">Saved Delivery Addresses</h3>
          {user.addresses.length === 0 ? (
            <p className="mt-1.5 text-xs text-ink-secondary">No saved addresses yet.</p>
          ) : (
            <ul className="mt-2.5 grid gap-2 sm:grid-cols-2">
              {user.addresses.map((addr) => (
                <li
                  key={addr.id}
                  className="flex items-center justify-between rounded-xl border border-slate-200 bg-surface-bg px-3.5 py-2.5 text-xs"
                >
                  <div className="min-w-0">
                    <span className="font-bold text-brand-hover">{addr.label}</span>
                    <span className="mx-1.5 text-slate-300">•</span>
                    <span className="text-ink-primary">{addr.address_line}</span>
                    <span className="ml-1.5 text-ink-secondary">({addr.city})</span>
                  </div>
                  {addr.is_default && (
                    <span className="shrink-0 rounded-full bg-brand-light px-2 py-0.5 text-[10px] font-bold text-brand-hover">
                      Default
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}

          <form onSubmit={(e) => void onAddAddress(e)} className="mt-3 flex flex-wrap gap-2">
            <input
              type="text"
              aria-label="Address label"
              value={newAddrLabel}
              onChange={(e) => setNewAddrLabel(e.target.value)}
              placeholder="Label"
              className="w-28 rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            />
            <input
              type="text"
              aria-label="Delivery address"
              value={newAddrLine}
              onChange={(e) => setNewAddrLine(e.target.value)}
              placeholder="New delivery address..."
              minLength={3}
              className="flex-1 min-w-[200px] rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-xs text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            />
            <button
              type="submit"
              disabled={submitting || newAddrLine.trim().length < 3}
              className="rounded-xl border border-brand-primary px-4 py-2 text-xs font-bold text-brand-primary hover:bg-brand-light disabled:opacity-50 transition"
            >
              Add Address
            </button>
          </form>
        </div>
      </section>
    );
  }

  // Unauthenticated Landing Hero + Login/Signup Onboarding
  return (
    <div className="grid gap-6 lg:grid-cols-12 items-start">
      {/* Left 7 cols: Brand Hero & Value Proposition */}
      <section className="lg:col-span-7 rounded-2xl border border-orange-100 bg-white p-6 sm:p-8 shadow-sm space-y-6">
        <div className="inline-flex items-center gap-2 rounded-full bg-brand-light px-3 py-1 text-xs font-bold text-brand-hover">
          <span className="h-2 w-2 rounded-full bg-brand-primary" aria-hidden="true" />
          Good food. Just a wish away.
        </div>

        <div className="space-y-3">
          <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-ink-primary leading-tight">
            Order food by talking to <span className="text-brand-primary">Twiggy Genie</span>.
          </h1>
          <p className="text-sm sm:text-base text-ink-secondary leading-relaxed max-w-xl">
            Ask in English, Hindi, or Hinglish. Discover curated local restaurants and dishes with
            deterministic dietary, allergen, budget, and confirmation guardrails built in.
          </p>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-slate-100 bg-surface-bg p-4">
            <div className="text-xs font-bold text-brand-primary">01 · Conversational</div>
            <p className="mt-1 text-xs text-ink-secondary leading-relaxed">
              Streamed AI ordering powered by official <code>/mcp</code> tools with live cart sync.
            </p>
          </div>
          <div className="rounded-xl border border-slate-100 bg-surface-bg p-4">
            <div className="text-xs font-bold text-brand-primary">02 · Personalized</div>
            <p className="mt-1 text-xs text-ink-secondary leading-relaxed">
              Set your city, delivery address, diet (Veg, Jain, Egg, Non-Veg), and budget once.
            </p>
          </div>
          <div className="rounded-xl border border-slate-100 bg-surface-bg p-4">
            <div className="text-xs font-bold text-brand-primary">03 · Safety-First</div>
            <p className="mt-1 text-xs text-ink-secondary leading-relaxed">
              Hard backend checks for allergens, open status, and explicit checkout confirmation.
            </p>
          </div>
        </div>

        <div className="rounded-xl border border-slate-100 bg-brand-light/40 p-4 text-xs text-ink-secondary">
          <strong className="text-ink-primary">6 Supported Cities:</strong> Bengaluru, Mumbai,
          Delhi, Hyderabad, Chennai, and Pune · <strong className="text-ink-primary">120+</strong>{" "}
          dataset restaurants · <strong className="text-ink-primary">Simulated</strong> order
          tracking.
        </div>
      </section>

      {/* Right 5 cols: Login / Signup & Preference Onboarding */}
      <section className="lg:col-span-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        {formError && (
          <div role="alert" className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-status-nonveg">
            {formError}
          </div>
        )}
        {formSuccess && (
          <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-status-veg">
            {formSuccess}
          </div>
        )}

        <div className="mb-5 flex gap-2 rounded-xl bg-surface-bg p-1">
          <button
            type="button"
            onClick={() => setAuthMode("login")}
            className={`flex-1 rounded-lg py-2 text-xs font-bold transition ${
              authMode === "login"
                ? "bg-white text-brand-primary shadow-sm"
                : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => setAuthMode("signup")}
            className={`flex-1 rounded-lg py-2 text-xs font-bold transition ${
              authMode === "signup"
                ? "bg-white text-brand-primary shadow-sm"
                : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Create Account
          </button>
        </div>

        <form onSubmit={(e) => void onAuthSubmit(e)} className="grid gap-3.5 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label htmlFor="auth-email" className="block text-xs font-medium text-ink-secondary">
              Email
            </label>
            <input
              id="auth-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            />
          </div>

          <div className="sm:col-span-2">
            <label htmlFor="auth-password" className="block text-xs font-medium text-ink-secondary">
              Password {authMode === "signup" && "(min 8 chars)"}
            </label>
            <input
              id="auth-password"
              type="password"
              required
              minLength={authMode === "signup" ? 8 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
            />
          </div>

          {authMode === "signup" && (
            <>
              <div>
                <label htmlFor="auth-name" className="block text-xs font-medium text-ink-secondary">
                  Name
                </label>
                <input
                  id="auth-name"
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Your name"
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="auth-city" className="block text-xs font-medium text-ink-secondary">
                  City
                </label>
                <select
                  id="auth-city"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                >
                  {SUPPORTED_CITIES.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="auth-diet" className="block text-xs font-medium text-ink-secondary">
                  Dietary Preference
                </label>
                <select
                  id="auth-diet"
                  value={diet}
                  onChange={(e) => setDiet(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                >
                  {SUPPORTED_DIETS.map((d) => (
                    <option key={d.value} value={d.value}>{d.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="auth-budget" className="block text-xs font-medium text-ink-secondary">
                  Budget (₹, optional)
                </label>
                <input
                  id="auth-budget"
                  type="number"
                  min={1}
                  placeholder="e.g. 500"
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                />
              </div>
              <div className="sm:col-span-2">
                <label htmlFor="auth-address" className="block text-xs font-medium text-ink-secondary">
                  Delivery Address (optional)
                </label>
                <input
                  id="auth-address"
                  type="text"
                  placeholder="e.g. Indiranagar 100ft Road"
                  value={addressLine}
                  onChange={(e) => setAddressLine(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-surface-bg px-3 py-2 text-sm text-ink-primary focus:border-brand-primary focus:bg-white focus:outline-none"
                />
              </div>
              <div className="sm:col-span-2">
                <span className="block text-xs font-medium text-ink-secondary">Allergens to Exclude</span>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {CANONICAL_ALLERGENS.map((a) => (
                    <label
                      key={a}
                      className={`inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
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

          <div className="sm:col-span-2 pt-1">
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-xl bg-brand-primary px-6 py-3 text-sm font-bold text-white shadow-sm transition hover:bg-brand-hover disabled:opacity-50"
            >
              {submitting
                ? "Please wait..."
                : authMode === "login"
                  ? "Sign In & Start Ordering"
                  : "Create Account & Set Preferences"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
