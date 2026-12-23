import { Siren } from "lucide-react";
import { Badge } from "@/components/ui/badge";

export function UrgentBadge() {
  return (
    <Badge tone="urgent">
      <Siren aria-hidden />
      Urgent
    </Badge>
  );
}
