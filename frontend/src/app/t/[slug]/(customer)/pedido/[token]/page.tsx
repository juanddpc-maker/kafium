import { OrderTracker } from "./order-tracker";

/** The customer's private link to follow an order placed from the menu. */
export default async function TrackPage({
  params,
}: {
  params: Promise<{ slug: string; token: string }>;
}) {
  const { slug, token } = await params;
  return <OrderTracker slug={slug} token={token} />;
}
