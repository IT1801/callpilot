import { Lock } from "lucide-react";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { DemoCustomer } from "@/lib/api-schemas";

const LOCK_REASON_ID = "calling-as-lock-reason";

type Props = {
  customers: DemoCustomer[];
  value: string | null;
  onChange: (customerId: string) => void;
  lockedReason: string | null;
};

export function CallingAsSelector({ customers, value, onChange, lockedReason }: Props) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor="calling-as">Calling as</Label>
      <Select value={value ?? ""} onValueChange={onChange} disabled={lockedReason !== null}>
        <SelectTrigger
          id="calling-as"
          className="w-full data-[size=default]:h-11"
          aria-describedby={lockedReason ? LOCK_REASON_ID : undefined}
        >
          <SelectValue placeholder="Choose a customer" />
        </SelectTrigger>
        <SelectContent>
          {customers.map((customer) => (
            <SelectItem key={customer.id} value={customer.id} className="min-h-11">
              <span className="font-medium">{customer.name}</span>
              <span className="font-mono text-muted-foreground">{customer.maskedPhone}</span>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {lockedReason ? (
        <p id={LOCK_REASON_ID} className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <Lock className="size-3.5" aria-hidden />
          {lockedReason}
        </p>
      ) : null}
    </div>
  );
}
