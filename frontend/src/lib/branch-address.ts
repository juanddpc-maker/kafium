/** A branch's street address and map pin, as the API stores it (all optional). */
export type BranchAddress = {
  street?: string;
  neighborhood?: string;
  postal_code?: string;
  city?: string;
  state?: string;
  references?: string;
  maps_url?: string;
  lat?: number;
  lng?: number;
};

/** The 32 Mexican states and the time zone most of each uses (same list as the API). */
export const STATES: Record<string, string> = {
  Aguascalientes: "America/Mexico_City",
  "Baja California": "America/Tijuana",
  "Baja California Sur": "America/Mazatlan",
  Campeche: "America/Merida",
  Chiapas: "America/Mexico_City",
  Chihuahua: "America/Chihuahua",
  "Ciudad de México": "America/Mexico_City",
  Coahuila: "America/Monterrey",
  Colima: "America/Mexico_City",
  Durango: "America/Monterrey",
  "Estado de México": "America/Mexico_City",
  Guanajuato: "America/Mexico_City",
  Guerrero: "America/Mexico_City",
  Hidalgo: "America/Mexico_City",
  Jalisco: "America/Mexico_City",
  Michoacán: "America/Mexico_City",
  Morelos: "America/Mexico_City",
  Nayarit: "America/Mazatlan",
  "Nuevo León": "America/Monterrey",
  Oaxaca: "America/Mexico_City",
  Puebla: "America/Mexico_City",
  Querétaro: "America/Mexico_City",
  "Quintana Roo": "America/Cancun",
  "San Luis Potosí": "America/Mexico_City",
  Sinaloa: "America/Mazatlan",
  Sonora: "America/Hermosillo",
  Tabasco: "America/Mexico_City",
  Tamaulipas: "America/Monterrey",
  Tlaxcala: "America/Mexico_City",
  Veracruz: "America/Mexico_City",
  Yucatán: "America/Merida",
  Zacatecas: "America/Mexico_City",
};

/** "Av. Revolución 1234, Zona Centro, 22000 Tijuana, Baja California" */
export function formatAddress(a: BranchAddress | undefined): string {
  if (!a) return "";
  const cityLine = [a.postal_code, a.city].filter(Boolean).join(" ");
  return [a.street, a.neighborhood, cityLine, a.state].filter(Boolean).join(", ");
}

/** 6641234567 -> "664 123 4567" */
export function formatPhone(p: string | null | undefined): string {
  if (!p) return "";
  return p.length === 10 ? `${p.slice(0, 3)} ${p.slice(3, 6)} ${p.slice(6)}` : p;
}
