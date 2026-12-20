"use client";

import { Send } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const CUSTOMER_LABEL = "Say as the customer (test mode, no microphone)";

export function FakeUtteranceForm({ onSend, label = CUSTOMER_LABEL }: { onSend: (text: string) => void; label?: string }) {
  const [text, setText] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = text.trim();
    if (!trimmed) return;
    onSend(trimmed);
    setText("");
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-1.5">
      <Label htmlFor="fake-utterance">{label}</Label>
      <div className="flex gap-2">
        <Input
          id="fake-utterance"
          value={text}
          onChange={(event) => setText(event.target.value)}
          autoComplete="off"
          className="h-11"
        />
        <Button type="submit" size="lg" disabled={text.trim() === ""}>
          <Send aria-hidden />
          Send
        </Button>
      </div>
    </form>
  );
}
