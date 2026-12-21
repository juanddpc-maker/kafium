/**
 * Kafium brand identity (brief §3). The only place raw colour values live,
 * together with tokens.css. Components use semantic tokens, never these.
 */
export const brand = {
  name: "Kafium",
  tagline: "Beyond the Cup", // always English, whatever the UI locale
  descriptor: "Coffee Business Management Platform",
  whiteLabelSignature: "Powered by Kafium",
} as const;

export const palette = {
  espresso: "#29221D",
  roast: "#6F4E37",
  caramel: "#C69C6D",
  cream: "#F5EFE6",
  sage: "#52796F",
  white: "#FFFFFF",
  charcoal: "#1C1917",
  muted: "#78716C",
  border: "#E7E0D7",
  success: "#15803D",
  warning: "#B45309",
  error: "#B91C1C",
  info: "#2563EB",
} as const;

export type TenantColors = {
  primary: string;
  secondary: string;
  accent: string;
  background: string;
};

const HEX = /^#[0-9A-Fa-f]{6}$/;

/** True for a safe #RRGGBB value (the only format the API stores). */
export function isHexColor(value: unknown): value is string {
  return typeof value === "string" && HEX.test(value);
}

function luminance(hex: string): number {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

/** WCAG contrast ratio between two #RRGGBB colours. */
export function contrastRatio(a: string, b: string): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** Readable text colour (cream or charcoal) on top of `background`. */
export function foregroundFor(background: string): string {
  return contrastRatio(background, palette.charcoal) >= contrastRatio(background, palette.cream)
    ? palette.charcoal
    : palette.cream;
}

/**
 * CSS custom properties for a tenant. Values that are not strict #RRGGBB are
 * dropped (the Kafium defaults from tokens.css then apply), so tenant data can
 * never inject CSS.
 */
export function tenantCssVariables(colors: Partial<TenantColors>): Record<string, string> {
  const vars: Record<string, string> = {};
  if (isHexColor(colors.primary)) {
    vars["--tenant-primary"] = colors.primary;
    vars["--tenant-primary-foreground"] = foregroundFor(colors.primary);
  }
  if (isHexColor(colors.secondary)) vars["--tenant-secondary"] = colors.secondary;
  if (isHexColor(colors.accent)) {
    vars["--tenant-accent"] = colors.accent;
    vars["--tenant-accent-foreground"] = foregroundFor(colors.accent);
  }
  if (isHexColor(colors.background)) vars["--tenant-background"] = colors.background;
  return vars;
}
