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

/** Roughly the middle of each state, to frame the map before a pin is placed. */
export const STATE_CENTERS: Record<string, [number, number]> = {
  Aguascalientes: [21.88, -102.29],
  "Baja California": [32.4, -116.4],
  "Baja California Sur": [24.14, -110.31],
  Campeche: [19.83, -90.53],
  Chiapas: [16.75, -93.12],
  Chihuahua: [28.63, -106.07],
  "Ciudad de México": [19.43, -99.13],
  Coahuila: [25.42, -101.0],
  Colima: [19.24, -103.72],
  Durango: [24.02, -104.66],
  "Estado de México": [19.29, -99.65],
  Guanajuato: [21.02, -101.26],
  Guerrero: [17.55, -99.5],
  Hidalgo: [20.1, -98.76],
  Jalisco: [20.67, -103.35],
  Michoacán: [19.7, -101.19],
  Morelos: [18.92, -99.23],
  Nayarit: [21.5, -104.89],
  "Nuevo León": [25.67, -100.31],
  Oaxaca: [17.07, -96.72],
  Puebla: [19.04, -98.21],
  Querétaro: [20.59, -100.39],
  "Quintana Roo": [21.16, -86.85],
  "San Luis Potosí": [22.15, -100.98],
  Sinaloa: [24.81, -107.39],
  Sonora: [29.07, -110.96],
  Tabasco: [17.99, -92.93],
  Tamaulipas: [23.74, -99.15],
  Tlaxcala: [19.32, -98.24],
  Veracruz: [19.18, -96.14],
  Yucatán: [20.97, -89.62],
  Zacatecas: [22.77, -102.58],
};
