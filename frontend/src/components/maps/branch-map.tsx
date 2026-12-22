"use client";

import "leaflet/dist/leaflet.css";

import type { Map as LeafletMap, Marker } from "leaflet";
import { useTranslations } from "next-intl";
import { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

export type Pin = { lat: number; lng: number };

// Mexico as a whole until a pin is placed.
const MEXICO: [number, number] = [23.6, -102.5];

/**
 * OpenStreetMap map with the branch's pin (free, no key; tile usage policy:
 * attribution shown, light use only). With `onPick`, tapping the map or
 * dragging the pin moves it.
 */
export function BranchMap({
  pin,
  onPick,
  focus,
  className,
  testid = "branch-map",
}: {
  pin: Pin | null;
  /** Where to look while there is no pin (e.g. the chosen state's capital). */
  focus?: [number, number] | null;
  onPick?: (pin: Pin) => void;
  className?: string;
  testid?: string;
}) {
  const t = useTranslations("maps");
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<LeafletMap | null>(null);
  const marker = useRef<Marker | null>(null);
  const pick = useRef(onPick);
  const place = useRef<(p: Pin) => void>(() => {});
  // The latest pin, for when the map finishes loading.
  const pinRef = useRef(pin);
  const focusRef = useRef(focus);

  useEffect(() => {
    pick.current = onPick;
  }, [onPick]);

  useEffect(() => {
    let cancelled = false;
    void import("leaflet").then((L) => {
      if (cancelled || !box.current || map.current) return;
      const m = L.map(box.current, { scrollWheelZoom: false }).setView(MEXICO, 4);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      }).addTo(m);
      const icon = L.divIcon({
        className: "",
        html: '<span class="block size-5 -translate-y-2 rounded-full border-2 border-background bg-tenant-primary shadow-md"></span>',
        iconSize: [20, 20],
        iconAnchor: [10, 10],
      });
      place.current = (p: Pin) => {
        if (!marker.current) {
          marker.current = L.marker([p.lat, p.lng], {
            icon,
            draggable: Boolean(pick.current),
            keyboard: false,
          }).addTo(m);
          marker.current.on("dragend", () => {
            const ll = marker.current!.getLatLng();
            pick.current?.({ lat: round(ll.lat), lng: round(ll.lng) });
          });
        } else marker.current.setLatLng([p.lat, p.lng]);
      };
      if (pick.current) {
        m.on("click", (e) => {
          const p = { lat: round(e.latlng.lat), lng: round(e.latlng.lng) };
          place.current(p);
          pick.current?.(p);
        });
      }
      map.current = m;
      if (pinRef.current) {
        place.current(pinRef.current);
        m.setView([pinRef.current.lat, pinRef.current.lng], 16);
      } else if (focusRef.current) m.setView(focusRef.current, 11);
    });
    return () => {
      cancelled = true;
      map.current?.remove();
      map.current = null;
      marker.current = null;
    };
  }, []);

  useEffect(() => {
    pinRef.current = pin;
    if (pin && map.current) place.current(pin);
  }, [pin]);

  // Only when the place changes (a new array each render must not re-center).
  const focusLat = focus?.[0];
  const focusLng = focus?.[1];
  useEffect(() => {
    focusRef.current = focusLat === undefined ? null : [focusLat, focusLng!];
    if (focusRef.current && !pinRef.current && map.current)
      map.current.setView(focusRef.current, 11);
  }, [focusLat, focusLng]);

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <div
        ref={box}
        className="relative z-0 h-56 w-full overflow-hidden rounded-lg border border-border bg-muted"
        role="application"
        aria-label={onPick ? t("pickLabel") : t("viewLabel")}
        data-testid={testid}
        data-pin={pin ? `${pin.lat},${pin.lng}` : ""}
      />
      {onPick ? <p className="text-xs text-muted-foreground">{t("pickHint")}</p> : null}
    </div>
  );
}

function round(n: number): number {
  return Math.round(n * 1e6) / 1e6;
}

/** "Cómo llegar": opens Google Maps (app or web) with directions. No key needed. */
export function directionsUrl(pin: Pin | null, address?: string): string | null {
  if (pin) return `https://www.google.com/maps/dir/?api=1&destination=${pin.lat},${pin.lng}`;
  if (address)
    return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(address)}`;
  return null;
}
