const INDIA_TIME_ZONE = "Asia/Kolkata";
const SECONDS_PER_MINUTE = 60;
const SECONDS_PER_HOUR = 3600;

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
