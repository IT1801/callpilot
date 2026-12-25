import { Lock } from "lucide-react";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { DemoCustomer } from "@/lib/api-schemas";

const LOCK_REASON_ID = "phone-owner-lock-reason";
const LOCKED_REASON = "Can't change whose phone this is during a call.";

type PhoneOwnerPickerProps = {
  customers: DemoCustomer[];
  value: string | null;
  onChange: (customerId: string) => void;
  isLocked: boolean;
};

export function PhoneOwnerPicker({ customers, value, onChange, isLocked }: PhoneOwnerPickerProps) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor="phone-owner">This is the phone of</Label>
      <Select value={value ?? ""} onValueChange={onChange} disabled={isLocked}>
        <SelectTrigger
          id="phone-owner"
          className="w-full data-[size=default]:h-11"
          aria-describedby={isLocked ? LOCK_REASON_ID : undefined}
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
      {isLocked ? (
        <p id={LOCK_REASON_ID} className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <Lock className="size-3.5" aria-hidden />
          {LOCKED_REASON}
        </p>
      ) : null}
    </div>
  );
}
