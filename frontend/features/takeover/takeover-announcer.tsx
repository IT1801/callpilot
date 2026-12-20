import type { Announcement } from "./takeover-state";

export function TakeoverAnnouncer({ announcement }: { announcement: Announcement | null }) {
  return (
    <p role="status" aria-live="polite" className="sr-only">
      {announcement && <span key={announcement.id}>{announcement.text}</span>}
    </p>
  );
}
