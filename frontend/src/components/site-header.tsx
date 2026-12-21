import Link from "next/link";

import { brand } from "@kafium/branding";

import { KafiumLogo } from "@/components/kafium-logo";
import { LocaleSwitcher, ThemeToggle } from "@/components/preferences";

export function SiteHeader({ title }: { title?: string }) {
  return (
    <header className="border-b border-border bg-background/80 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4">
        <Link href="/" className="flex items-center gap-2 font-semibold">
          <KafiumLogo className="size-7" />
          <span>{title ?? brand.name}</span>
        </Link>
        <div className="flex items-center gap-2">
          <LocaleSwitcher />
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
