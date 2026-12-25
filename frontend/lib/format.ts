const INDIA_TIME_ZONE = "Asia/Kolkata";
const SECONDS_PER_MINUTE = 60;
const SECONDS_PER_HOUR = 3600;
const PAISE_PER_RUPEE = 100;

const wholeRupeeFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const rupeeAndPaiseFormat = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const dateFormat = new Intl.DateTimeFormat("en-IN", {
  timeZone: INDIA_TIME_ZONE,
  day: "numeric",
  month: "short",
  year: "numeric",
});

const timeFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: INDIA_TIME_ZONE,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

export function formatRupees(rupees: number): string {
  const format = Number.isInteger(rupees) ? wholeRupeeFormat : rupeeAndPaiseFormat;
  return `₹${format.format(rupees)}`;
}

export function formatRupeesFromPaise(paise: number): string {
  return formatRupees(paise / PAISE_PER_RUPEE);
}

export function formatIstDate(isoTimestamp: string): string {
  return dateFormat.format(new Date(isoTimestamp));
}

export function formatIstTime(isoTimestamp: string): string {
  return timeFormat.format(new Date(isoTimestamp));
}

function padTwoDigits(value: number): string {
  return String(value).padStart(2, "0");
}

export function formatDuration(totalMs: number): string {
  const totalSeconds = Math.max(0, Math.floor(totalMs / 1000));
  const hours = Math.floor(totalSeconds / SECONDS_PER_HOUR);
  const minutes = Math.floor((totalSeconds % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE);
  const seconds = totalSeconds % SECONDS_PER_MINUTE;
  const minutesAndSeconds = `${padTwoDigits(minutes)}:${padTwoDigits(seconds)}`;
  return hours > 0 ? `${hours}:${minutesAndSeconds}` : minutesAndSeconds;
}

export function formatCallDuration(startedAt: string, endedAt: string | null, nowMs: number): string {
  const endMs = endedAt ? new Date(endedAt).getTime() : nowMs;
  return formatDuration(endMs - new Date(startedAt).getTime());
}
