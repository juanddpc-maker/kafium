import { TenantDetail } from "./tenant-detail";

export default async function TenantPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <TenantDetail slug={slug} />;
}
