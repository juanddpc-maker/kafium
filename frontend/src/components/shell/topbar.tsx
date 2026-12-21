import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

import { LocaleSwitcher, ThemeToggle } from "@/components/preferences";

export function Topbar({ crumbs, end }: { crumbs: string[]; end?: ReactNode }) {
  return (
    <>
      <ol className="flex min-w-0 items-center gap-1.5 text-sm" aria-label="Breadcrumb">
        {crumbs.map((c, i) => (
          <li key={`${c}-${i}`} className="flex min-w-0 items-center gap-1.5">
            {i > 0 ? <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" /> : null}
            <span
              className={
                i === crumbs.length - 1 ? "truncate font-medium" : "truncate text-muted-foreground"
              }
            >
              {c}
            </span>
          </li>
        ))}
      </ol>
      <div className="ml-auto flex items-center gap-1.5">
        {end}
        <LocaleSwitcher />
        <ThemeToggle />
      </div>
    </>
  );
}
