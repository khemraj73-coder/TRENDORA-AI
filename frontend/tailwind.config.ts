import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        midnight: "#080d16",
        panel: "#111a27",
        teal: "#48e0c1",
      },
    },
  },
  plugins: [],
} satisfies Config;
