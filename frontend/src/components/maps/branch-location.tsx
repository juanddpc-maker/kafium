"use client";

import { MapPin, Navigation, Phone } from "lucide-react";
import { useTranslations } from "next-intl";

import { type BranchAddress, formatAddress, formatPhone } from "@/lib/branch-address";

import { BranchMap, directionsUrl } from "./branch-map";

/** What a customer sees of a branch: address, map with its pin, directions and phone. */
export function BranchLocation({
  name,
  address,
  phone,
  showMap = true,
}: {
  name: string;
  address: BranchAddress;
  phone: string | null;
  showMap?: boolean;
}) {
  const t = useTranslations("maps");
  const line = formatAddress(address);
  const pin =
    address.lat !== undefined && address.lng !== undefined
      ? { lat: address.lat, lng: address.lng }
      : null;
  // The owner's own Google Maps link opens their place as Google shows it.
  const directions = address.maps_url ?? directionsUrl(pin, line ? `${name}, ${line}` : undefined);
  return (
    <div className="flex flex-col gap-3" data-testid="branch-location">
      <div className="flex items-start gap-3">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-tenant-accent/15 text-tenant-accent">
          <MapPin className="size-5" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <p className="font-semibold">{name}</p>
          {line ? (
            <p className="text-sm text-muted-foreground" data-testid="branch-location-address">
              {line}
            </p>
          ) : null}
          {address.references ? (
            <p className="text-xs text-muted-foreground">{address.references}</p>
          ) : null}
        </div>
      </div>
      {showMap && pin ? <BranchMap pin={pin} testid="branch-location-map" /> : null}
      <div className="flex flex-wrap gap-2">
        {directions ? (
          <a
            href={directions}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-9 items-center gap-2 rounded-md bg-tenant-primary px-3 text-sm font-medium text-tenant-primary-foreground"
            data-testid="branch-directions"
          >
            <Navigation className="size-4" aria-hidden="true" />
            {t("directions")}
          </a>
        ) : null}
        {phone ? (
          <a
            href={`tel:+52${phone}`}
            className="inline-flex h-9 items-center gap-2 rounded-md border border-border px-3 text-sm"
            data-testid="branch-call"
          >
            <Phone className="size-4" aria-hidden="true" />
            {t("call")} {formatPhone(phone)}
          </a>
        ) : null}
      </div>
    </div>
  );
}
