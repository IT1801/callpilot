import { CallDetailView } from "@/features/calls/call-detail-view";

export const metadata = { title: "Call · CallPilot" };

export default async function CallDetailPage({ params }: PageProps<"/calls/[id]">) {
  const { id } = await params;
  return <CallDetailView callId={id} />;
}
