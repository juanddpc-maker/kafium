import type { PublicTenantProfile } from "@/lib/api";

/** Cafeteria initial tile + name, used by the staff sidebar, customer header and login. */
export function TenantBrand({
  profile,
  subtitle,
  size = "md",
}: {
  profile: PublicTenantProfile;
  subtitle?: string;
  size?: "md" | "lg";
}) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <div
        className={
          (size === "lg" ? "size-12 rounded-xl text-lg " : "size-9 rounded-lg text-sm ") +
          "flex shrink-0 items-center justify-center bg-tenant-primary font-bold text-tenant-primary-foreground shadow-sm dark:bg-tenant-accent dark:text-tenant-accent-foreground"
        }
        aria-hidden="true"
      >
        {profile.commercial_name.charAt(0)}
      </div>
      <div className="min-w-0">
        <p
          className={(size === "lg" ? "text-lg " : "text-sm ") + "truncate font-semibold"}
          data-testid="tenant-name"
        >
          {profile.commercial_name}
        </p>
        {subtitle ? <p className="truncate text-xs text-muted-foreground">{subtitle}</p> : null}
      </div>
    </div>
  );
}
