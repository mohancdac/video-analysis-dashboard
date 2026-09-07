/** @type {import('tailwindcss').Config} */

// The palette from the design canvas, in one place. Nothing in the app may hardcode a hex:
// two definitions of "high risk red" is how an export and a page quietly stop agreeing.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    // Replaced, not extended -- Tailwind's default palette is 22 hues nobody here should
    // reach for, and leaving it in place makes `bg-red-500` available and plausible.
    colors: {
      transparent: "transparent",
      current: "currentColor",
      surface: {
        page: "#0f172a",
        card: "#1e293b",
        line: "#334155",
        "line-strong": "#475569",
      },
      ink: {
        head: "#f8fafc",
        body: "#e2e8f0",
        muted: "#94a3b8",
        faint: "#64748b",
      },
      accent: { DEFAULT: "#3b82f6", link: "#93c5fd", fill: "#172554", line: "#1e3a8a" },
      // A hint of colour, not a signal. Softened deliberately: an analyst reads these for
      // hours, and a saturated band shouts louder than the finding it describes.
      risk: {
        "high-fill": "#2b1f24", "high-line": "#55383f", "high-text": "#d7a1a1",
        "med-fill": "#2a2319", "med-line": "#544733", "med-text": "#d3b489",
        // Grey, not green. A low-risk channel is not good news, it is simply not the
        // target, and green would congratulate the reader for a miss.
        "low-fill": "#232e3c", "low-line": "#3c4c60", "low-text": "#a8b6c7",
        // No fill and a dashed line. Low and Unassessed are both grey and must never
        // merge: "looked and found nothing" and "nobody has looked" are different claims.
        "none-line": "#3a4759", "none-text": "#64748b",
      },
      // The one place green survives, so it means exactly one thing anywhere in the product:
      // the channel is still up.
      live: { fill: "#1f2b27", line: "#3a5047", text: "#9cbfae" },
      // Graph only, and deliberately louder than the palette above.
      //
      // The rest of this console is read for hours as text, so its risk colours are hints.
      // A network canvas is the opposite problem: a 3px border on a 14px dot at 60% zoom,
      // against a dark field, with no words next to it. The muted lines were invisible there.
      // Kept as their own group rather than by brightening `risk`, because a badge in a table
      // must NOT get louder — the two are read completely differently.
      graph: {
        page: "#0b1220",
        node: "#233145",
        high: "#e05a5a",
        medium: "#e0a23c",
        low: "#5b9bd5",
        none: "#7c8da3",
        bot: "#a78bfa",
        edge: "#56698a",
        // The channel being investigated. White, because it is the one node whose identity
        // the reader already knows and must never lose in the middle of its own network.
        focus: "#f8fafc",
        label: "#cbd5e1",
      },
    },
    fontFamily: {
      // No webfont. The host has no internet, so a Google font would silently fall back in
      // production and look nothing like the design.
      sans: ["ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Helvetica Neue",
             "Arial", "sans-serif"],
      // Anything an analyst may copy: channel ids, handles, hashes, wallet addresses.
      mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "Liberation Mono",
             "monospace"],
    },
    fontSize: {
      xs: ["11.5px", "1.5"],
      sm: ["12px", "1.55"],
      base: ["12.5px", "1.6"],
      md: ["13px", "1.55"],
      lg: ["15px", "1.4"],
      xl: ["17px", "1.3"],
    },
    borderRadius: { none: "0", sm: "4px", DEFAULT: "6px", full: "9999px" },
    extend: {
      spacing: { control: "36px", "control-sm": "30px" },
    },
  },
  plugins: [],
};
