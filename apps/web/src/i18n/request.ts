import { cookies } from "next/headers";
import { getRequestConfig } from "next-intl/server";

import { LOCALE_COOKIE, resolveLocale } from "@/lib/locale";

// Locale lives in a cookie, not the URL: tenant paths stay /t/{slug}/... and
// production subdomains map 1:1 onto them.
export default getRequestConfig(async () => {
  const store = await cookies();
  const locale = resolveLocale(store.get(LOCALE_COOKIE)?.value);
  return {
    locale,
    timeZone: "America/Mexico_City",
    messages: (await import(`../messages/${locale}.json`)).default,
  };
});
