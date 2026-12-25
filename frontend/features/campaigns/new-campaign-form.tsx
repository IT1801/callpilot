"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";
import type { CampaignRefusal } from "@/lib/api-schemas";
import { asCampaignRefusal, createCampaign } from "./campaign-upload-api";
import { CsvDropzone } from "./csv-dropzone";
import { UploadErrorList, UploadPreviewPanel } from "./upload-preview-panel";
import { useUploadPreview } from "./use-upload-preview";

const TOO_LARGE_MESSAGE = "That file is larger than 1 MB. Upload a smaller borrower list.";
const CREATE_FAILED_MESSAGE = "Couldn't create the campaign. Try again.";
const NAME_ERROR_ID = "campaign-name-error";

type Rejection = { refusal: CampaignRefusal | null; message: string | null };

function toRejection(failure: unknown): Rejection {
  const refusal = failure instanceof ApiError && failure.status === 422 ? asCampaignRefusal(failure.body) : null;
  if (refusal) return { refusal, message: null };
  const isTooLarge = failure instanceof ApiError && failure.status === 413;
  return { refusal: null, message: isTooLarge ? TOO_LARGE_MESSAGE : CREATE_FAILED_MESSAGE };
}

export function NewCampaignForm() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [isCreating, setIsCreating] = useState(false);
  const [rejection, setRejection] = useState<Rejection | null>(null);
  const upload = useUploadPreview();
  const nameError = rejection?.refusal?.nameError ?? null;
  const createdErrors = rejection?.refusal?.errors ?? [];

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!upload.file) return;
    setIsCreating(true);
    setRejection(null);
    try {
      const campaign = await createCampaign(name, upload.file);
      router.push(`/campaigns/${campaign.id}`);
    } catch (failure) {
      setRejection(toRejection(failure));
      setIsCreating(false);
    }
  }

  return (
    <section aria-labelledby="new-campaign-heading" className="max-w-2xl">
      <h1 id="new-campaign-heading" className="mb-4 font-heading text-xl font-semibold">
        New campaign
      </h1>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="campaign-name">Campaign name</Label>
          <Input
            id="campaign-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoComplete="off"
            aria-invalid={nameError !== null}
            aria-describedby={nameError ? NAME_ERROR_ID : undefined}
          />
          {nameError ? (
            <p id={NAME_ERROR_ID} className="text-sm text-danger">
              {nameError}
            </p>
          ) : null}
        </div>
        <CsvDropzone onFile={upload.choose} />
        <UploadPreviewPanel state={upload.state} />
        {createdErrors.length > 0 ? <UploadErrorList errors={createdErrors} /> : null}
        {rejection?.message ? (
          <p role="alert" className="text-sm text-danger">
            {rejection.message}
          </p>
        ) : null}
        <Button type="submit" size="lg" className="w-fit" disabled={!upload.isCleanPreview || isCreating}>
          Create campaign
        </Button>
      </form>
    </section>
  );
}
