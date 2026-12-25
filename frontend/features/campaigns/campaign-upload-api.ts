import { apiPost } from "@/lib/api";
import type { CampaignRefusal, CampaignSummary, UploadPreview } from "@/lib/api-schemas";

export function previewBorrowerFile(file: File): Promise<UploadPreview> {
  const form = new FormData();
  form.append("file", file);
  return apiPost<UploadPreview>("/campaigns/preview", form);
}

export function createCampaign(name: string, file: File): Promise<CampaignSummary> {
  const form = new FormData();
  form.append("name", name);
  form.append("file", file);
  return apiPost<CampaignSummary>("/campaigns", form);
}

export function startRun(campaignId: string): Promise<void> {
  return apiPost<void>(`/campaigns/${encodeURIComponent(campaignId)}/run`);
}

export function asCampaignRefusal(body: unknown): CampaignRefusal | null {
  const candidate = body as Partial<CampaignRefusal> | null;
  return Array.isArray(candidate?.errors) ? (candidate as CampaignRefusal) : null;
}

export function stopRun(campaignId: string): Promise<void> {
  return apiPost<void>(`/campaigns/${encodeURIComponent(campaignId)}/stop`);
}
