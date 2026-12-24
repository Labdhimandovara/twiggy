"use client";

import { useState } from "react";
import { FALLBACK_FOOD_IMAGE } from "@/lib/foodImages";

export function DietBadge({ vegType, jain }: { vegType: string; jain: boolean }) {
  const normalized = vegType.toLowerCase();
  const isVeg = normalized === "veg";
  const isEgg = normalized === "egg";
  const borderClass = isVeg
    ? "border-status-veg"
    : isEgg
      ? "border-amber-600"
      : "border-status-nonveg";
  const dotClass = isVeg
    ? "bg-status-veg"
    : isEgg
      ? "bg-amber-600"
      : "bg-status-nonveg";

  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium">
      <span
        aria-label={isVeg ? "Vegetarian" : isEgg ? "Contains egg" : "Non-vegetarian"}
        title={isVeg ? "Vegetarian" : isEgg ? "Contains egg" : "Non-vegetarian"}
        className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border ${borderClass} bg-white`}
      >
        <span className={`h-2 w-2 rounded-full ${dotClass}`} />
      </span>
      {jain && (
        <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-status-veg border border-emerald-200">
          Jain
        </span>
      )}
    </span>
  );
}

export function SpiceIndicator({ level }: { level: number }) {
  const clamped = Math.max(0, Math.min(5, Math.round(level)));
  const label =
    clamped === 0
      ? "Mild"
      : clamped <= 2
        ? "Medium"
        : clamped <= 3
          ? "Spicy"
          : "Very Spicy";
  return (
    <span
      className="inline-flex items-center gap-1 text-[11px] text-ink-secondary"
      title={`Spice level ${clamped}/5 (${label})`}
    >
      {label}
    </span>
  );
}

export function FoodPhoto({
  src,
  alt,
  className = "h-24 w-24",
  showLabel = false,
}: {
  src: string;
  alt: string;
  className?: string;
  showLabel?: boolean;
}) {
  const [imgSrc, setImgSrc] = useState(src);

  return (
    <div className={`relative shrink-0 overflow-hidden rounded-xl bg-brand-light/50 ${className}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={imgSrc}
        alt={alt}
        loading="lazy"
        decoding="async"
        onError={() => {
          if (imgSrc !== FALLBACK_FOOD_IMAGE) {
            setImgSrc(FALLBACK_FOOD_IMAGE);
          }
        }}
        className="h-full w-full object-cover"
      />
      {showLabel && (
        <span className="absolute bottom-1 right-1 rounded bg-black/55 px-1.5 py-0.5 text-[9px] font-medium text-white backdrop-blur-[2px]">
          Representative
        </span>
      )}
    </div>
  );
}
