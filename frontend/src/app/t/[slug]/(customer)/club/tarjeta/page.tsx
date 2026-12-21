import { loadTenant } from "../../../tenant-profile";
import { ClubCard } from "./club-card";

export default async function CardPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  return <ClubCard slug={lookup.profile.slug} name={lookup.profile.commercial_name} />;
}
