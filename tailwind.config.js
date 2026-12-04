/** Design tokens live as CSS variables in assets/tailwind.css (light + dark).
 *  Tailwind colours reference those variables so every utility is theme-aware. */
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

module.exports = {
  content: ["./app/templates/**/*.html", "./app/static/js/**/*.js"],
  // Classes composed at runtime in Jinja/JS (e.g. "bg-t{{ tier }}", "badge-{{ tone }}").
  safelist: [
    { pattern: /^(bg|text|border)-(t0|t1|t2|t3)$/ },
    { pattern: /^badge-(t0|t1|t2|t3|neutral|primary|success|warning|danger)$/ },
    { pattern: /^bg-(primary|success|warning|danger|subtle)$/ },
    { pattern: /^alert-(info|success|warning|danger)$/ },
  ],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: token("bg"),
        surface: token("surface"),
        "surface-2": token("surface-2"),
        line: token("line"),
        ink: token("ink"),
        muted: token("muted"),
        subtle: token("subtle"),
        primary: token("primary"),
        "primary-ink": token("primary-ink"),
        accent: token("accent"),
        success: token("success"),
        warning: token("warning"),
        danger: token("danger"),
        t0: token("t0"),
        t1: token("t1"),
        t2: token("t2"),
        t3: token("t3"),
      },
      fontFamily: {
        sans: ['"Geist"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"Geist Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
        display: ['"Instrument Serif"', "ui-serif", "Georgia", "serif"],
      },
      fontSize: {
        caption: ["0.75rem", { lineHeight: "1rem" }],
        label: ["0.8125rem", { lineHeight: "1.25rem", fontWeight: "500" }],
        body: ["0.9375rem", { lineHeight: "1.5rem" }],
        h3: ["1.125rem", { lineHeight: "1.75rem", fontWeight: "600" }],
        h2: ["1.5rem", { lineHeight: "2rem", fontWeight: "600", letterSpacing: "-0.01em" }],
        h1: ["2.25rem", { lineHeight: "2.625rem", fontWeight: "600", letterSpacing: "-0.025em" }],
        display: ["clamp(2.75rem, 6vw, 4.75rem)", { lineHeight: "1.02", letterSpacing: "-0.035em" }],
      },
      borderRadius: { xl: "0.875rem", "2xl": "1.125rem" },
      boxShadow: {
        card: "0 1px 0 0 rgb(var(--line) / 0.6), 0 8px 24px -12px rgb(0 0 0 / 0.25)",
        lift: "0 1px 0 0 rgb(var(--line) / 0.8), 0 18px 40px -16px rgb(0 0 0 / 0.45)",
        glow: "0 0 0 1px rgb(var(--primary) / 0.5), 0 8px 30px -6px rgb(var(--primary) / 0.45)",
      },
      transitionTimingFunction: {
        spring: "cubic-bezier(0.34, 1.56, 0.64, 1)",
        out: "cubic-bezier(0.22, 1, 0.36, 1)",
      },
      maxWidth: { content: "76rem" },
    },
  },
  plugins: [],
};
