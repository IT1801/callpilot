import { CampaignDetailView } from "@/features/campaigns/campaign-detail-view";

export const metadata = { title: "Campaign · CallPilot" };

export default async function CampaignDetailPage({ params }: PageProps<"/campaigns/[id]">) {
  const { id } = await params;
  return <CampaignDetailView campaignId={id} />;
}
