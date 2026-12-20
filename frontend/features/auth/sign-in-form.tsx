"use client";

import { OctagonX } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, apiPost } from "@/lib/api";

const CREDENTIALS_REJECTED_MESSAGE = "Incorrect email or password.";
const TOO_MANY_ATTEMPTS_MESSAGE = "Too many sign-in attempts. Try again in 15 minutes.";
const TOO_MANY_REQUESTS_STATUS = 429;
const SERVICE_UNAVAILABLE_MESSAGE = "Couldn't reach the server. Try again.";
const ERROR_ID = "sign-in-error";

function toErrorMessage(failure: unknown): string {
  if (failure instanceof ApiError && failure.status === TOO_MANY_REQUESTS_STATUS) {
    return TOO_MANY_ATTEMPTS_MESSAGE;
  }
  const isRejected =
    failure instanceof ApiError && failure.status >= 400 && failure.status < 500;
  return isRejected ? CREDENTIALS_REJECTED_MESSAGE : SERVICE_UNAVAILABLE_MESSAGE;
}

export function SignInForm() {
  const router = useRouter();
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") ?? "").trim();
    const password = String(form.get("password") ?? "");
    if (!email || !password) {
      setErrorMessage(CREDENTIALS_REJECTED_MESSAGE);
      return;
    }
    setIsSubmitting(true);
    setErrorMessage(null);
    try {
      await apiPost(
        "/auth/sign-in",
        { email, password },
        { redirectOnUnauthorized: false },
      );
      router.replace("/calls");
    } catch (failure) {
      setErrorMessage(toErrorMessage(failure));
      setIsSubmitting(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="email">Email</Label>
        <Input
          id="email"
          name="email"
          type="email"
          autoComplete="username"
          required
          aria-invalid={errorMessage ? true : undefined}
          aria-describedby={errorMessage ? ERROR_ID : undefined}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="password">Password</Label>
        <Input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          aria-invalid={errorMessage ? true : undefined}
          aria-describedby={errorMessage ? ERROR_ID : undefined}
        />
      </div>
      {errorMessage ? (
        <p id={ERROR_ID} role="alert" className="flex items-center gap-1.5 text-sm text-danger">
          <OctagonX className="size-3.5 shrink-0" aria-hidden />
          {errorMessage}
        </p>
      ) : null}
      <Button type="submit" disabled={isSubmitting}>
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
