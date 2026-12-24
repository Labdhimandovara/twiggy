"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type VoiceLang = "auto" | "en-IN" | "hi-IN" | "hinglish";

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}
interface SpeechRecognitionResultLike {
  isFinal: boolean;
  [index: number]: SpeechRecognitionAlternativeLike;
}
interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}
interface SpeechRecognitionErrorEventLike {
  error: string;
}
interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

declare global {
  interface Window {
    SpeechRecognition?: new () => SpeechRecognitionLike;
    webkitSpeechRecognition?: new () => SpeechRecognitionLike;
  }
}

interface VoiceGenieControlsProps {
  onTranscriptReady: (text: string) => void;
  voiceOutputEnabled: boolean;
  onToggleVoiceOutput: (enabled: boolean) => void;
  isSpeaking: boolean;
  onStopSpeaking: () => void;
  disabled?: boolean;
}

export function speakGenieText(
  text: string,
  lang: VoiceLang,
  onStateChange: (speaking: boolean) => void
): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
    const cleaned = text.replace(/\*\*/g, "").replace(/`/g, "").slice(0, 400);
    if (!cleaned.trim()) return;
    const utter = new SpeechSynthesisUtterance(cleaned);
    utter.lang = lang === "hi-IN" ? "hi-IN" : "en-IN";
    utter.rate = 1.02;
    utter.onstart = () => onStateChange(true);
    utter.onend = () => onStateChange(false);
    utter.onerror = () => onStateChange(false);
    window.speechSynthesis.speak(utter);
  } catch {
    onStateChange(false);
  }
}

export function stopGenieSpeech(onStateChange?: (speaking: boolean) => void): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore
    }
  }
  onStateChange?.(false);
}

export default function VoiceGenieControls({
  onTranscriptReady,
  voiceOutputEnabled,
  onToggleVoiceOutput,
  isSpeaking,
  onStopSpeaking,
  disabled,
}: VoiceGenieControlsProps) {
  const [supported, setSupported] = useState<boolean>(false);
  const [ttsSupported, setTtsSupported] = useState<boolean>(false);
  const [lang, setLang] = useState<VoiceLang>("auto");
  const [status, setStatus] = useState<"idle" | "listening" | "processing">("idle");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const secureOk = window.isSecureContext || window.location.hostname === "localhost";
    setSupported(Boolean(SR && secureOk));
    setTtsSupported("speechSynthesis" in window);
    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
    };
  }, []);

  const startListening = useCallback(() => {
    setVoiceError(null);
    if (typeof window === "undefined") return;
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setVoiceError("Voice input is not supported in this browser. Please type your message below.");
      return;
    }
    try {
      const rec = new SR();
      rec.lang = lang === "hi-IN" ? "hi-IN" : "en-IN";
      rec.interimResults = true;
      rec.continuous = false;
      rec.maxAlternatives = 1;

      rec.onstart = () => setStatus("listening");
      rec.onresult = (event) => {
        let combined = "";
        let isFinal = false;
        for (let i = 0; i < event.results.length; i++) {
          combined += event.results[i][0]?.transcript || "";
          if (event.results[i].isFinal) isFinal = true;
        }
        if (combined.trim()) {
          if (isFinal) setStatus("processing");
          onTranscriptReady(combined.trim());
        }
      };
      rec.onerror = (ev) => {
        setStatus("idle");
        if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
          setVoiceError("Microphone permission denied. Enable mic access in browser settings or type below.");
        } else if (ev.error === "no-speech") {
          setVoiceError("No speech detected. Please try again.");
        } else if (ev.error !== "aborted") {
          setVoiceError(`Voice recognition unavailable (${ev.error}). You can type your request below.`);
        }
      };
      rec.onend = () => {
        setStatus("idle");
      };
      recognitionRef.current = rec;
      rec.start();
    } catch {
      setStatus("idle");
      setVoiceError("Could not start microphone on this browser. Please type your message.");
    }
  }, [lang, onTranscriptReady]);

  const stopListening = useCallback(() => {
    try {
      recognitionRef.current?.stop();
    } catch {
      // ignore
    }
    setStatus("idle");
  }, []);

  return (
    <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
      <div className="flex flex-wrap items-center gap-1.5">
        {supported ? (
          status === "listening" ? (
            <button
              type="button"
              onClick={stopListening}
              className="inline-flex items-center gap-1.5 rounded-full bg-red-600 px-2.5 py-1 font-semibold text-white shadow-sm hover:bg-red-700"
            >
              <span className="h-2 w-2 animate-ping rounded-full bg-white" />
              Stop Listening
            </button>
          ) : (
            <button
              type="button"
              disabled={disabled || status === "processing"}
              onClick={startListening}
              aria-label="Start voice input"
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2.5 py-1 font-medium text-ink-primary hover:border-brand-primary hover:text-brand-primary disabled:opacity-50"
            >
              <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 fill-current" aria-hidden="true">
                <path d="M12 14a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3Zm5-3a1 1 0 1 0-2 0 3 3 0 0 1-6 0 1 1 0 1 0-2 0 5 5 0 0 0 4 4.9V19H9a1 1 0 1 0 0 2h6a1 1 0 1 0 0-2h-2v-3.1A5 5 0 0 0 17 11Z" />
              </svg>
              {status === "processing" ? "Processing..." : "Voice"}
            </button>
          )
        ) : (
          <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-ink-secondary">
            Voice unavailable in this browser — type below
          </span>
        )}

        <select
          aria-label="Voice language"
          value={lang}
          onChange={(e) => setLang(e.target.value as VoiceLang)}
          className="rounded-full border border-slate-200 bg-white px-2 py-1 text-[11px] text-ink-secondary outline-none focus:border-brand-primary"
        >
          <option value="auto">Auto (EN / HI / Hinglish)</option>
          <option value="en-IN">English (India)</option>
          <option value="hi-IN">हिन्दी (Hindi)</option>
          <option value="hinglish">Hinglish</option>
        </select>
      </div>

      <div className="flex items-center gap-2">
        {ttsSupported && (
          <label className="inline-flex cursor-pointer items-center gap-1 text-ink-secondary">
            <input
              type="checkbox"
              checked={voiceOutputEnabled}
              onChange={(e) => onToggleVoiceOutput(e.target.checked)}
              className="accent-brand-primary"
            />
            <span>Read replies</span>
          </label>
        )}
        {isSpeaking && (
          <button
            type="button"
            onClick={onStopSpeaking}
            className="rounded-full border border-red-200 bg-red-50 px-2 py-0.5 font-semibold text-red-700 hover:bg-red-100"
          >
            Stop Audio
          </button>
        )}
      </div>

      {voiceError && (
        <p className="w-full text-[11px] text-amber-700">{voiceError}</p>
      )}
    </div>
  );
}
