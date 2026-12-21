"use client";

import QRCode from "qrcode";
import { useEffect, useState } from "react";

/** QR image for a value (card link or customer code). Rendered locally, no network. */
export function QrCode({
  value,
  label,
  size = 200,
}: {
  value: string;
  label: string;
  size?: number;
}) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    QRCode.toDataURL(value, { margin: 1, width: size * 2, errorCorrectionLevel: "M" })
      .then((url) => !cancelled && setSrc(url))
      .catch(() => !cancelled && setSrc(null));
    return () => {
      cancelled = true;
    };
  }, [value, size]);
  return (
    <div
      className="flex items-center justify-center rounded-xl bg-background p-2 ring-1 ring-border"
      style={{ width: size + 16, height: size + 16 }}
    >
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- local data URL
        <img src={src} alt={label} width={size} height={size} data-testid="qr-code" />
      ) : null}
    </div>
  );
}

/** Stamp grid: filled dots for collected stamps. */
export function StampGrid({ balance, required }: { balance: number; required: number }) {
  const shown = Math.min(balance, required);
  return (
    <div className="grid grid-cols-5 gap-2" aria-hidden="true">
      {Array.from({ length: required }, (_, i) => (
        <span
          key={i}
          className={
            i < shown
              ? "aspect-square rounded-full bg-tenant-accent shadow-inner"
              : "aspect-square rounded-full border-2 border-dashed border-tenant-accent/40"
          }
        />
      ))}
    </div>
  );
}

export const cardUrl = (origin: string, slug: string, token: string) =>
  `${origin}/t/${slug}/club/tarjeta#${token}`;
