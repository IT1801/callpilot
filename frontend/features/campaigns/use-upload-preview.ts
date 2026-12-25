"use client";

import { useCallback, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { previewBorrowerFile } from "./campaign-upload-api";
import type { PreviewState } from "./upload-preview-panel";

const TOO_LARGE_MESSAGE = "That file is larger than 1 MB. Upload a smaller borrower list.";
const CHECK_FAILED_MESSAGE = "Couldn't check that file. Try again.";

function failureMessage(failure: unknown): string {
  return failure instanceof ApiError && failure.status === 413 ? TOO_LARGE_MESSAGE : CHECK_FAILED_MESSAGE;
}

export function useUploadPreview() {
  const [file, setFile] = useState<File | null>(null);
  const [state, setState] = useState<PreviewState>({ kind: "empty" });

  const latestRequestId = useRef(0);

  const choose = useCallback(async (chosen: File) => {
    const requestId = ++latestRequestId.current;
    const applyIfLatest = (next: PreviewState) => {
      if (requestId === latestRequestId.current) setState(next);
    };
    setFile(chosen);
    setState({ kind: "loading" });
    try {
      applyIfLatest({ kind: "ready", preview: await previewBorrowerFile(chosen) });
    } catch (failure) {
      applyIfLatest({ kind: "failed", message: failureMessage(failure) });
    }
  }, []);

  const isCleanPreview = state.kind === "ready" && state.preview.errors.length === 0;
  return { file, state, choose, isCleanPreview };
}
