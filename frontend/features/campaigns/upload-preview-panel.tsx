import { CircleCheck, OctagonX } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import type { UploadError, UploadPreview } from "@/lib/api-schemas";

export type PreviewState =
  | { kind: "empty" }
  | { kind: "loading" }
  | { kind: "failed"; message: string }
  | { kind: "ready"; preview: UploadPreview };

function describeRow(error: UploadError): string {
  return error.row === null ? error.message : `Row ${error.row}: ${error.message}`;
}

export function UploadErrorList({ errors }: { errors: UploadError[] }) {
  return (
    <div role="alert" tabIndex={0} className="rounded-md border border-danger/25 bg-danger-tint p-3">
      <p className="mb-1 flex items-center gap-1.5 text-sm font-medium text-danger">
        <OctagonX className="size-3.5" aria-hidden />
        Fix these before creating the campaign
      </p>
      <ul className="list-disc pl-5 text-sm">
        {errors.map((error, index) => (
          <li key={index}>{describeRow(error)}</li>
        ))}
      </ul>
    </div>
  );
}

function PreviewSummary({ preview }: { preview: UploadPreview }) {
  const isClean = preview.errors.length === 0;
  return (
    <div className="flex flex-col gap-2">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-mono font-medium">{preview.fileName}</span>
        <span>{preview.rowCount} {preview.rowCount === 1 ? "row" : "rows"}</span>
        {isClean ? (
          <Badge tone="success">
            <CircleCheck aria-hidden />
            No errors
          </Badge>
        ) : null}
      </p>
      {isClean ? null : <UploadErrorList errors={preview.errors} />}
    </div>
  );
}

function PreviewContent({ state }: { state: PreviewState }) {
  if (state.kind === "loading") {
    return (
      <div role="status" aria-label="Checking file" className="flex flex-col gap-1">
        <span className="text-sm text-muted-foreground">Checking file…</span>
        <Skeleton className="h-10 w-full" />
      </div>
    );
  }
  if (state.kind === "failed") {
    return (
      <p role="alert" className="text-sm text-danger">
        {state.message}
      </p>
    );
  }
  return state.kind === "ready" ? <PreviewSummary preview={state.preview} /> : null;
}

export function UploadPreviewPanel({ state }: { state: PreviewState }) {
  return (
    <div aria-live="polite">
      <PreviewContent state={state} />
    </div>
  );
}
