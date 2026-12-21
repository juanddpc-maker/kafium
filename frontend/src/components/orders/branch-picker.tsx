"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

export type BranchOption = { code: string; name: string };

const storageKey = (slug: string) => `kf_branch_${slug}`;

/**
 * The branch this device works for. Remembered per cafeteria in localStorage
 * (a preference, not a credential); the API still validates it on every call.
 */
export function useBranch(slug: string, branches: BranchOption[]) {
  // Staff screens render only in the browser (after <SessionGate> has a
  // session), so reading localStorage in the initializer can't break hydration.
  const [code, setCode] = useState(() => {
    const saved = typeof window === "undefined" ? null : localStorage.getItem(storageKey(slug));
    return saved && branches.some((b) => b.code === saved) ? saved : (branches[0]?.code ?? "");
  });
  const choose = (next: string) => {
    setCode(next);
    localStorage.setItem(storageKey(slug), next);
  };
  return [code, choose] as const;
}

export function BranchPicker({
  branches,
  value,
  onChange,
}: {
  branches: BranchOption[];
  value: string;
  onChange: (code: string) => void;
}) {
  const t = useTranslations("branch");
  if (branches.length < 2) return null;
  return (
    <label className="flex items-center gap-2 text-sm font-medium">
      {t("label")}
      <select
        className="h-9 rounded-md border border-border bg-background px-3 text-sm"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        data-testid="branch-picker"
      >
        {branches.map((b) => (
          <option key={b.code} value={b.code}>
            {b.name}
          </option>
        ))}
      </select>
    </label>
  );
}
