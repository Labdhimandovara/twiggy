# Twiggy Genie — Food Photography Attribution & Mapping Record

All food photographs are stored locally under `frontend/public/images/food/` so the UI never depends on unstable external image URLs.

## Asset Inventory & Licensing

| File | Category | Dietary Scope | Source & License |
| :--- | :--- | :--- | :--- |
| `south-indian-dosa.jpg` | South Indian (Dosa, Idli, Vada, Upma, Uttapam) | Vegetarian / Jain-friendly | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `biryani-veg.jpg` | Vegetable Biryani, Pulao, Veg Rice | Vegetarian | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `biryani-nonveg.jpg` | Chicken / Mutton / Egg Biryani | Non-Vegetarian / Egg | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `north-indian-paneer.jpg` | Paneer Curries, Dal, Veg Thali, Naan | Vegetarian | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `north-indian-nonveg.jpg` | Butter Chicken, Mutton Curry, Tikka Masala | Non-Vegetarian | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `seafood-coastal.jpg` | Coastal Fish Fry, Prawn Curry, Crab Masala | Non-Vegetarian (Seafood) | Wikimedia Commons (`CC BY-SA 4.0`, local cached copy) |
| `chinese-veg.jpg` | Veg Hakka Noodles, Veg Fried Rice, Manchurian | Vegetarian | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `chinese-nonveg.jpg` | Chilli Chicken, Chicken Fried Rice, Egg Noodles | Non-Vegetarian / Egg | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `street-food-chaat.jpg` | Pav Bhaji, Vada Pav, Bhel Puri, Chaat | Vegetarian | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `healthy-bowl.jpg` | Quinoa Bowl, Millet Khichdi, Sprouts Salad | Vegetarian / Jain-friendly | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `healthy-grilled.jpg` | Grilled Chicken Salad, Egg Protein Bowl | Non-Vegetarian / Egg | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |
| `desserts-indian.jpg` | Gulab Jamun, Rasmalai, Sweets & Desserts | Vegetarian | Original studio food photography generated for Twiggy Genie (authorized workspace asset) |

## Dietary Image Safety Rule
`frontend/src/lib/foodImages.ts` enforces that **vegetarian and Jain-friendly dishes never map to non-vegetarian or seafood photography**, regardless of dish name ambiguity. All food photos are labeled as representative dish/cuisine photos in the UI.
