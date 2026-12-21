import type { ReactNode } from "react";

import { SiteHeader } from "@/components/site-header";

// Kafium Control is always Kafium-branded, never tenant-branded.
export default function ControlLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <SiteHeader title="Kafium Control" />
      <main className="mx-auto max-w-5xl px-4 py-12">{children}</main>
    </>
  );
}
