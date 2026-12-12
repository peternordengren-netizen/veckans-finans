/**
 * Kontroll av om senaste veckan saknas, så att en misslyckad eller utebliven automatisk
 * körning syns direkt på sidan.
 *
 * Körs i webbläsaren när sidan öppnas, inte vid bygget: om måndagens körning aldrig blev av
 * byggs sidan inte heller om, och då måste kontrollen ändå slå till.
 */

/** ISO-vecka ("2026-W42") för ett kalenderdatum. */
export function isoWeek(year: number, month: number, day: number): string {
  const d = new Date(Date.UTC(year, month - 1, day));
  const weekday = d.getUTCDay() || 7; // måndag = 1 … söndag = 7
  d.setUTCDate(d.getUTCDate() + 4 - weekday); // torsdagen i samma vecka avgör året
  const isoYear = d.getUTCFullYear();
  const week = Math.ceil(((d.getTime() - Date.UTC(isoYear, 0, 1)) / 86_400_000 + 1) / 7);
  return `${isoYear}-W${String(week).padStart(2, "0")}`;
}

/** Förra ISO-veckan räknat från nu i Europe/Stockholm. */
export function previousWeek(now: Date): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Stockholm",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(now);
  const get = (type: string) => Number(parts.find((p) => p.type === type)!.value);
  const weekAgo = new Date(Date.UTC(get("year"), get("month") - 1, get("day") - 7));
  return isoWeek(weekAgo.getUTCFullYear(), weekAgo.getUTCMonth() + 1, weekAgo.getUTCDate());
}

/**
 * Varningstext om senaste veckan är äldre än förra veckan, annars null.
 * Veckosträngarna har fast format och kan jämföras som text.
 */
export function missingWeekWarning(latest: string | null, now: Date): string | null {
  const expected = previousWeek(now);
  if (latest !== null && latest >= expected) return null;
  return `Vecka ${Number(expected.split("-W")[1])} saknas – se logs/weekly/`;
}

/**
 * Varning när Claude är utloggad i de schemalagda körningarna (data/status/claude-auth.json):
 * "Claude utloggad sedan 8 dec. 08:13 – kör claude auth login. Claude-stegen körs inte tills dess."
 */
export function claudeAuthWarning(since: string, now: Date): string {
  const fmt = (d: Date, opts: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Stockholm", ...opts }).format(d);
  const s = new Date(since);
  const time = fmt(s, { hour: "2-digit", minute: "2-digit" });
  const sameDay = fmt(s, { dateStyle: "short" }) === fmt(now, { dateStyle: "short" });
  const when = sameDay ? `i dag ${time}` : `${fmt(s, { day: "numeric", month: "short" })} ${time}`;
  return `Claude utloggad sedan ${when} – kör claude auth login. Claude-stegen (rapportutfall, bedömningar, ` +
    `sammanfattningar) körs inte tills dess.`;
}

/**
 * Påminnelse de sista warnDays dagarna innan Claudes inloggning går ut (data/status/claude-login.json):
 * "Claudes inloggning går ut 8 jan. 10:21 (om 3 dagar) – kör claude auth login". Tom sträng när det är längre kvar.
 */
export function claudeLoginWarning(expiresAt: string, now: Date, warnDays = 7): string {
  const e = new Date(expiresAt);
  if (e.getTime() - now.getTime() > warnDays * 86_400_000) return "";
  const fmt = (d: Date, opts: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Stockholm", ...opts }).format(d);
  const dayKey = (d: Date) => fmt(d, { year: "numeric", month: "2-digit", day: "2-digit" });
  const days = Math.round((Date.parse(dayKey(e)) - Date.parse(dayKey(now))) / 86_400_000);
  const left = days <= 0 ? (e < now ? "har gått ut" : "i dag") : days === 1 ? "i morgon" : `om ${days} dagar`;
  const when = `${fmt(e, { day: "numeric", month: "short" })} ${fmt(e, { hour: "2-digit", minute: "2-digit" })}`;
  return `Claudes inloggning går ut ${when} (${left}) – kör claude auth login`;
}

/**
 * Varning när ett Claude-steg stoppats av användningsgränsen (data/status/claude-limit.json):
 * "Claudes användningsgräns nådd – försöker igen efter 08:00", med datum om återställningen inte är i dag.
 * resetAt null: tiden gick inte att läsa ut ur Claudes svar.
 */
export function claudeLimitWarning(resetAt: string | null, now: Date): string {
  if (resetAt === null) return "Claudes användningsgräns nådd – försöker igen efter återställningen";
  const fmt = (d: Date, opts: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Stockholm", ...opts }).format(d);
  const reset = new Date(resetAt);
  const time = fmt(reset, { hour: "2-digit", minute: "2-digit" });
  const sameDay = fmt(reset, { dateStyle: "short" }) === fmt(now, { dateStyle: "short" });
  const when = sameDay ? time : `${fmt(reset, { day: "numeric", month: "short" })} ${time}`;
  return `Claudes användningsgräns nådd – försöker igen efter ${when}`;
}
