import { CircleDashed } from "lucide-react";
import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

export type PendingSectionKey =
  "pos" | "kitchen" | "club" | "customers" | "stock" | "reports" | "settings";

/** Which delivery brings each unfinished section (null = after the three deliveries). */
export const PENDING_ENTREGA: Record<PendingSectionKey, number | null> = {
  pos: 2,
  kitchen: 2,
  club: 3,
  customers: 3,
  stock: null,
  reports: null,
  settings: null,
};

/**
 * A section that is not built yet. It stays visible on purpose: it says what
 * it will do and in which delivery it arrives, so nothing missing is hidden.
 */
export async function PendingSection({ section }: { section: PendingSectionKey }) {
  const nav = await getTranslations("tenant.nav");
  const p = await getTranslations("pending");
  const entrega = PENDING_ENTREGA[section];
  const items = p.raw(`items.${section}`) as string[];
  return (
    <>
      <PageHeader title={nav(section)} />
      <section
        className="rounded-xl border border-dashed border-border bg-background p-6 shadow-sm"
        data-testid="pending-section"
      >
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-warning/15 px-3 py-1 text-xs font-semibold text-warning">
            <CircleDashed className="size-3.5" aria-hidden="true" />
            {p("status")}
          </span>
          <p className="text-sm font-medium" data-testid="pending-arrives">
            {entrega ? p("arrives", { n: entrega }) : p("later")}
          </p>
        </div>
        <h2 className="mt-5 text-sm font-semibold text-muted-foreground">{p("whatTitle")}</h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm">
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>
    </>
  );
}

/** Sidebar badge text for an unfinished section. */
export async function pendingBadge(section: PendingSectionKey): Promise<string> {
  const p = await getTranslations("pending");
  const entrega = PENDING_ENTREGA[section];
  return entrega ? p("badge", { n: entrega }) : p("badgeLater");
}
