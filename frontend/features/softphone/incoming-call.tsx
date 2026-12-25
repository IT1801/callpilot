import { Phone, PhoneOff } from "lucide-react";
import { Button } from "@/components/ui/button";

const CALL_BUTTON_CLASS = "h-14 min-w-14 flex-1 px-6 text-base";

type IncomingCallProps = {
  caller: string;
  errorMessage: string | null;
  onAnswer: () => void;
  onDecline: () => void;
};

function RingingIcon() {
  return (
    <div className="relative grid size-24 place-items-center" aria-hidden="true">
      <span className="live-ring absolute inset-0 animate-live-ring rounded-full bg-live" />
      <span className="relative grid size-24 place-items-center rounded-full border border-border bg-surface-2">
        <Phone className="size-9" />
      </span>
    </div>
  );
}

export function IncomingCall({ caller, errorMessage, onAnswer, onDecline }: IncomingCallProps) {
  return (
    <section aria-labelledby="incoming-caller" className="flex flex-col items-center gap-6 py-6 text-center">
      <RingingIcon />
      <div role="alert" className="flex flex-col gap-1">
        <p className="text-sm text-muted-foreground">Incoming call</p>
        <h2 id="incoming-caller" className="font-heading text-2xl font-semibold">
          {caller}
        </h2>
      </div>
      {errorMessage ? <p role="alert" className="text-sm text-danger">{errorMessage}</p> : null}
      <div className="flex w-full gap-3">
        <Button variant="destructive" className={CALL_BUTTON_CLASS} onClick={onDecline}>
          <PhoneOff className="size-5" aria-hidden />
          Decline
        </Button>
        <Button className={`${CALL_BUTTON_CLASS} bg-success hover:bg-success/90`} onClick={onAnswer}>
          <Phone className="size-5" aria-hidden />
          Answer
        </Button>
      </div>
    </section>
  );
}
