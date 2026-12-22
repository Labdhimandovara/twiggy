import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          primary: "#FC8019",
          hover: "#E66B0C",
          light: "#FFF4E8",
        },
        surface: {
          bg: "#F8F8F8",
          card: "#FFFFFF",
        },
        ink: {
          primary: "#282C3F",
          secondary: "#686B78",
        },
        status: {
          veg: "#24963F",
          nonveg: "#D32F2F",
        },
      },
      fontFamily: {
        sans: ["Inter", "Manrope", "ui-sans-serif", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
