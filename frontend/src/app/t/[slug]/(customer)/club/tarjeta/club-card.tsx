"use client";

import { Loader2, PartyPopper } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { QrCode, StampGrid } from "@/components/club/qr-code";

type Card = {
  first_name: string;
  customer_code: string;
  balance_stamps: number;
  stamps_required: number;
  reward: Record<string, string>;
  rewards_redeemed: number;
  history: { type: "EARN" | "REDEEM" | "ADJUST"; stamps: number; at: string }[];
};

type State = { kind: "loading" } | { kind: "ok"; card: Card } | { kind: "notFound" | "noToken" };

/**
 * The customer's card. The secret is in the URL #fragment, which browsers
 * never send to a server; it goes to the API in a POST body only.
 */
export function ClubCard({ slug, name }: { slug: string; name: string }) {
  const t = useTranslations("club");
  const locale = useLocale();
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      const token = window.location.hash.slice(1);
      const next: Promise<State> =
        token.length < 20
          ? Promise.resolve({ kind: "noToken" })
          : fetch(`/api/v1/t/${slug}/public/club/card`, {
              method: "POST",
              headers: { "Content-Type": "application/json", Accept: "application/json" },
              body: JSON.stringify({ token }),
            })
              .then(async (res): Promise<State> =>
                res.ok ? { kind: "ok", card: (await res.json()) as Card } : { kind: "notFound" },
              )
              .catch((): State => ({ kind: "notFound" }));
      next.then((result) => !cancelled && setState(result));
    };
    load();
    // Opening another card link on the same page only changes the #fragment.
    window.addEventListener("hashchange", load);
    return () => {
      cancelled = true;
      window.removeEventListener("hashchange", load);
    };
  }, [slug]);

  if (state.kind === "loading") {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        {t("loading")}
      </p>
    );
  }
  if (state.kind !== "ok") {
    return (
      <p
        role="alert"
        className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm"
        data-testid="card-error"
      >
        {t(state.kind)}
      </p>
    );
  }
  const { card } = state;
  const full = card.balance_stamps >= card.stamps_required;
  const date = (iso: string) =>
    new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(iso));
  return (
    <div className="mx-auto flex max-w-sm flex-col gap-5" data-testid="club-card">
      <section className="rounded-3xl bg-tenant-primary p-6 text-tenant-primary-foreground shadow-lg">
        <p className="text-sm uppercase tracking-widest opacity-80">
          {t("title")} · {name}
        </p>
        <h1 className="mt-1 text-2xl font-semibold">{t("hello", { name: card.first_name })}</h1>
        <p className="mt-4 text-sm opacity-90" data-testid="card-progress">
          {t("progress", { balance: card.balance_stamps, required: card.stamps_required })}
        </p>
        <div className="mt-3 rounded-2xl bg-tenant-primary-foreground/10 p-4">
          <StampGrid balance={card.balance_stamps} required={card.stamps_required} />
        </div>
        <p className="mt-3 text-sm opacity-90">{card.reward[locale] ?? card.reward["es-MX"]}</p>
        {card.rewards_redeemed > 0 ? (
          <p className="mt-1 text-sm font-medium" data-testid="card-rewards">
            {t("rewardsRedeemed", { count: card.rewards_redeemed })}
          </p>
        ) : null}
      </section>
      {full ? (
        <p className="flex items-center gap-2 rounded-xl bg-success/15 p-4 text-sm font-medium text-success">
          <PartyPopper className="size-5" aria-hidden="true" />
          {t("ready")}
        </p>
      ) : null}
      <section className="flex flex-col items-center gap-2 rounded-2xl border border-border bg-background p-5 shadow-sm">
        <QrCode value={card.customer_code} label={card.customer_code} size={160} />
        <p className="font-mono text-xl font-semibold tracking-widest" data-testid="card-code">
          {card.customer_code}
        </p>
        <p className="text-center text-sm text-muted-foreground">{t("showCode")}</p>
      </section>
      {card.history.length ? (
        <section>
          <h2 className="mb-2 text-sm font-semibold">{t("history")}</h2>
          <ul className="divide-y divide-border rounded-xl border border-border bg-background text-sm">
            {card.history.map((h, i) => (
              <li key={i} className="flex justify-between px-4 py-2">
                <span>
                  {t(`types.${h.type}`)} · {date(h.at)}
                </span>
                <span className="font-semibold tabular-nums">
                  {h.stamps > 0 ? `+${h.stamps}` : h.stamps}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
