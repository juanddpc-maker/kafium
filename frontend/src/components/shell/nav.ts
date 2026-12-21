/** Navigation model shared by the server shells and the client sidebar. */
export type NavIcon =
  | "dashboard"
  | "pos"
  | "kitchen"
  | "menu"
  | "club"
  | "products"
  | "stock"
  | "reports"
  | "settings"
  | "tenants"
  | "plans"
  | "support"
  | "audit"
  | "home";

export type NavItem = {
  label: string;
  icon: NavIcon;
  /** Absent = not built yet: shown disabled with a "soon" badge. */
  href?: string;
};

export type NavGroup = { label: string; items: NavItem[] };
