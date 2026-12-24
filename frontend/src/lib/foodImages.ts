export interface FoodImageMeta {
  src: string;
  alt: string;
  isRepresentative: boolean;
}

export const FALLBACK_FOOD_IMAGE = "/images/food/healthy-bowl.jpg";

/**
 * Deterministically maps any of the 3,000 dataset dishes to an authorized local
 * food photograph using normalized dish name, category, cuisine, and strict
 * veg/Jain safety (veg & Jain dishes NEVER receive non-veg photography).
 */
export function getDishImage(params: {
  name: string;
  vegType?: string;
  jainFriendly?: boolean;
  category?: string;
  cuisine?: string;
}): FoodImageMeta {
  const n = params.name.toLowerCase();
  const cat = (params.category || "").toLowerCase();
  const cuis = (params.cuisine || "").toLowerCase();
  const veg = (params.vegType || "veg").toLowerCase();
  const isVegOnly = veg === "veg" || Boolean(params.jainFriendly);

  // 1. Desserts (always veg)
  if (
    n.includes("gulab") ||
    n.includes("jamun") ||
    n.includes("rasmalai") ||
    n.includes("kheer") ||
    n.includes("halwa") ||
    n.includes("ladoo") ||
    n.includes("sweet") ||
    n.includes("brownie") ||
    n.includes("cake") ||
    n.includes("ice cream") ||
    cat.includes("dessert") ||
    cuis.includes("dessert")
  ) {
    return {
      src: "/images/food/desserts-indian.jpg",
      alt: `Representative photo for ${params.name} (Indian dessert)`,
      isRepresentative: true,
    };
  }

  // 2. South Indian (always veg-safe)
  if (
    n.includes("dosa") ||
    n.includes("idli") ||
    n.includes("vada") ||
    n.includes("uttapam") ||
    n.includes("upma") ||
    n.includes("pongal") ||
    n.includes("sambar") ||
    cuis.includes("south indian")
  ) {
    return {
      src: "/images/food/south-indian-dosa.jpg",
      alt: `Representative photo for ${params.name} (South Indian)`,
      isRepresentative: true,
    };
  }

  // 3. Street food / Chaat (veg-safe unless explicitly non-veg)
  if (
    n.includes("pav") ||
    n.includes("bhaji") ||
    n.includes("bhel") ||
    n.includes("puri") ||
    n.includes("chaat") ||
    n.includes("samosa") ||
    cuis.includes("street food")
  ) {
    if (!isVegOnly && (n.includes("chicken") || n.includes("egg") || n.includes("mutton"))) {
      return {
        src: "/images/food/north-indian-nonveg.jpg",
        alt: `Representative photo for ${params.name}`,
        isRepresentative: true,
      };
    }
    return {
      src: "/images/food/street-food-chaat.jpg",
      alt: `Representative photo for ${params.name} (Street Food)`,
      isRepresentative: true,
    };
  }

  // 4. Biryani / Rice
  if (n.includes("biryani") || n.includes("pulao") || cuis.includes("biryani")) {
    if (isVegOnly) {
      return {
        src: "/images/food/biryani-veg.jpg",
        alt: `Representative photo for ${params.name} (Vegetarian Biryani)`,
        isRepresentative: true,
      };
    }
    return {
      src: "/images/food/biryani-nonveg.jpg",
      alt: `Representative photo for ${params.name} (Biryani)`,
      isRepresentative: true,
    };
  }

  // 5. Seafood (strictly guarded: veg/Jain NEVER gets seafood photo)
  if (
    !isVegOnly &&
    (n.includes("fish") ||
      n.includes("prawn") ||
      n.includes("crab") ||
      n.includes("coastal") ||
      n.includes("seafood") ||
      cuis.includes("seafood"))
  ) {
    return {
      src: "/images/food/seafood-coastal.jpg",
      alt: `Representative photo for ${params.name} (Coastal Seafood)`,
      isRepresentative: true,
    };
  }

  // 6. Chinese / Indo-Asian
  if (
    n.includes("noodle") ||
    n.includes("hakka") ||
    n.includes("manchurian") ||
    n.includes("fried rice") ||
    n.includes("chilli") ||
    n.includes("momos") ||
    cuis.includes("chinese")
  ) {
    if (isVegOnly) {
      return {
        src: "/images/food/chinese-veg.jpg",
        alt: `Representative photo for ${params.name} (Vegetarian Indo-Chinese)`,
        isRepresentative: true,
      };
    }
    return {
      src: "/images/food/chinese-nonveg.jpg",
      alt: `Representative photo for ${params.name} (Indo-Chinese)`,
      isRepresentative: true,
    };
  }

  // 7. Healthy / Salads / Bowls / Millet / Quinoa
  if (
    n.includes("salad") ||
    n.includes("quinoa") ||
    n.includes("millet") ||
    n.includes("sprouts") ||
    n.includes("bowl") ||
    n.includes("khichdi") ||
    n.includes("grilled") ||
    cuis.includes("healthy")
  ) {
    if (isVegOnly) {
      return {
        src: "/images/food/healthy-bowl.jpg",
        alt: `Representative photo for ${params.name} (Vegetarian Healthy Bowl)`,
        isRepresentative: true,
      };
    }
    return {
      src: "/images/food/healthy-grilled.jpg",
      alt: `Representative photo for ${params.name} (Grilled Bowl)`,
      isRepresentative: true,
    };
  }

  // 8. North Indian / Default fallback (strictly veg-safe when isVegOnly)
  if (isVegOnly) {
    return {
      src: "/images/food/north-indian-paneer.jpg",
      alt: `Representative photo for ${params.name} (Vegetarian)`,
      isRepresentative: true,
    };
  }
  return {
    src: "/images/food/north-indian-nonveg.jpg",
    alt: `Representative photo for ${params.name}`,
    isRepresentative: true,
  };
}

/**
 * Maps a restaurant's primary cuisine to a representative photograph.
 */
export function getCuisineImage(cuisine: string, diet?: string): FoodImageMeta {
  const cuis = cuisine.toLowerCase();
  const isVeg = diet === "veg" || diet === "jain";

  if (cuis.includes("south indian")) {
    return { src: "/images/food/south-indian-dosa.jpg", alt: `${cuisine} cuisine`, isRepresentative: true };
  }
  if (cuis.includes("dessert")) {
    return { src: "/images/food/desserts-indian.jpg", alt: `${cuisine} cuisine`, isRepresentative: true };
  }
  if (cuis.includes("street food")) {
    return { src: "/images/food/street-food-chaat.jpg", alt: `${cuisine} cuisine`, isRepresentative: true };
  }
  if (cuis.includes("healthy")) {
    return { src: "/images/food/healthy-bowl.jpg", alt: `${cuisine} cuisine`, isRepresentative: true };
  }
  if (cuis.includes("biryani")) {
    return {
      src: isVeg ? "/images/food/biryani-veg.jpg" : "/images/food/biryani-nonveg.jpg",
      alt: `${cuisine} cuisine`,
      isRepresentative: true,
    };
  }
  if (cuis.includes("chinese")) {
    return {
      src: isVeg ? "/images/food/chinese-veg.jpg" : "/images/food/chinese-nonveg.jpg",
      alt: `${cuisine} cuisine`,
      isRepresentative: true,
    };
  }
  if (cuis.includes("seafood") && !isVeg) {
    return { src: "/images/food/seafood-coastal.jpg", alt: `${cuisine} cuisine`, isRepresentative: true };
  }
  return {
    src: isVeg ? "/images/food/north-indian-paneer.jpg" : "/images/food/north-indian-nonveg.jpg",
    alt: `${cuisine} cuisine`,
    isRepresentative: true,
  };
}
