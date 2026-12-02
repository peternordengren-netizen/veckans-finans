/**
 * Visningstexter för fliken Swing (scripts/swing.py, scripts/swing_history.py). Ren modul (testas med node --test).
 * Etiketterna är beskrivande; inga ord som uppmanar till köp eller försäljning.
 */

/** Under så många fall visas historiken som "för få fall". */
export const MIN_CASES = 30;

/** Etikettens färgklass: utbrott, RSI, trend eller rapport. */
export function labelClass(label: string): string {
  if (label.startsWith("utbrott") || label.startsWith("bollinger")) return "breakout";
  if (label.startsWith("rsi2")) return "rsi";
  if (label.startsWith("trend") || label.endsWith("-cross")) return "trend";
  if (label.startsWith("rekyl") || label.startsWith("bbrekyl") || label.startsWith("vcp") || label.startsWith("oversald")) return "pullback";
  return "report";
}

/** Antal bolag per etikett, i etiketternas ordning. */
export function labelCounts(rows: { labels: string[] }[], order: string[]): { label: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const r of rows) for (const l of r.labels) counts.set(l, (counts.get(l) ?? 0) + 1);
  return order.map((label) => ({ label, count: counts.get(label) ?? 0 }));
}

const pctFmt = new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/**
 * Andel fall bättre än index: "49,3 % (±3,6)", med "för få fall" under MIN_CASES och "–" utan fall.
 */
export function shareText(s: { n: number; better: number | null; ci: number | null } | undefined): string {
  if (!s || s.n === 0 || s.better === null) return "–";
  const share = `${pctFmt.format(s.better * 100)} %`;
  if (s.n < MIN_CASES) return `${share} (för få fall)`;
  return s.ci === null ? share : `${share} (±${pctFmt.format(s.ci * 100)})`;
}

/** Skillnad mot alla dagar i procentenheter: "+2,0 pe", "−0,1 pe"; "–" utan underlag eller vid för få fall. */
export function vsBaseText(s: { n: number; better: number | null } | undefined, base: { better: number | null } | undefined): string {
  if (!s || !base || s.better === null || base.better === null || s.n < MIN_CASES) return "–";
  const d = (s.better - base.better) * 100;
  return `${new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" }).format(d)} pe`;
}

/** "3 dagar sedan (över förväntan)", "i dag", "–". */
export function reportText(days: number | null, verdict: string | null): string {
  if (days === null) return "–";
  const when = days === 0 ? "reaktionsdag" : days === 1 ? "1 dag sedan" : `${days} dagar sedan`;
  return verdict === "över" || verdict === "under" ? `${when} (${verdict} förväntan)` : when;
}

/** Etikettens färgklass för strategin Pullback i trend. */
export function isPullbackLabel(label: string): boolean {
  return label === "rekyl-i-trend" || label === "rekyl-vandsignal";
}

const priceFmt = new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Kursnivå med två decimaler, "–" utan värde. */
export function priceText(v: number | null | undefined): string {
  return v === null || v === undefined ? "–" : priceFmt.format(v);
}

/** "Hammer", "Bullish engulfing" eller "–". */
export function signalText(s: "hammer" | "engulfing" | null): string {
  return s === "hammer" ? "Hammer" : s === "engulfing" ? "Bullish engulfing" : "–";
}

/** "20 EMA" eller "50 MA". */
export function levelText(l: "ema20" | "ma50"): string {
  return l === "ema20" ? "20 EMA" : "50 MA";
}

/** Nivån gårdagens low nådde i Rekyl efter Bollingerutbrott: "mittbandet", "20 EMA" eller "mellan mittbandet och 20 EMA". */
export function bbLevelText(l: "mid" | "ema20" | "mellan"): string {
  return l === "mid" ? "mittbandet" : l === "ema20" ? "20 EMA" : "mellan mittbandet och 20 EMA";
}

/** Utbrottsdagen: "Utbrott 4 nov (3 d sedan), 4,1× omsättning", rapportdagen med utfallet mot förväntan, och om
 *  omsättningen i rekylen varit lägre än på utbrottsdagen. */
export function breakoutLines(
  b: { day: string; days_ago: number; volume_ratio: number; report: { verdict: string | null } | null },
  lowerVolume: boolean,
  shortDate: (iso: string) => string,
): { main: string; report: string | null; volume: string } {
  const verdict = b.report?.verdict === "över" || b.report?.verdict === "under" ? `, ${b.report.verdict} förväntan` : "";
  return {
    main: `Utbrott ${shortDate(b.day)} (${b.days_ago} d sedan), ${pctFmt.format(b.volume_ratio)}× omsättning`,
    report: b.report ? `rapportdag${verdict}` : null,
    volume: lowerVolume ? "lägre omsättning i rekylen" : "inte lägre omsättning i rekylen",
  };
}

/** Volymvillkoren i Rekyl efter Bollingerutbrott (scripts/bbrekyl.volume_checks), ett per rad med ✓ (uppfyllt) eller
 *  ✗ (ej uppfyllt) och siffrorna. th: gränserna ur swingfilen (utbrottet minst volumeRatio×, röda dagar högst redRatio×)
 *  och vilka villkor som är krav (required); övriga är rangkriterier. */
export function volumeRuleLines(
  v: {
    breakout_ratio: number; r1: boolean; red_days: number; red_max_ratio: number | null; r2: boolean;
    rekyl_avg_ratio: number | null; r3: boolean; up_volume: number; down_volume: number; r4: boolean;
  },
  th: { volumeRatio: number; redRatio: number; required: string[] },
): { ok: boolean; text: string }[] {
  const x = (n: number) => `${pctFmt.format(n)}×`;
  const x2 = (n: number) => `${priceFmt.format(n)}×`;
  const kind = (r: string) => (th.required.includes(r) ? "krav" : "rangkriterium");
  const total = v.up_volume + v.down_volume;
  return [
    { ok: v.r1, text: `Utbrottet ${x(v.breakout_ratio)} 20-dagarssnittet (${kind("r1")}: minst ${x(th.volumeRatio)})` },
    {
      ok: v.r2,
      text: v.red_days === 0 || v.red_max_ratio === null
        ? `Inga röda dagar i rekylen (${kind("r2")})`
        : `Röda dagar i rekylen högst ${x(v.red_max_ratio)} snittet (${kind("r2")}: högst ${x(th.redRatio)})`,
    },
    {
      ok: v.r3,
      text: v.rekyl_avg_ratio === null ? "Snittomsättning i rekylen saknas"
        // Två decimaler: en avrundning till 1,0× vore otydlig mot gränsen under 1,0×.
        : `Rekylen i snitt ${x2(v.rekyl_avg_ratio)} 20-dagarssnittet (${kind("r3")}: under 1,00×)`,
    },
    {
      ok: v.r4,
      text: total === 0 ? `Inga upp- eller neddagar i rekylen (${kind("r4")})`
        : `Uppdagar ${Math.round((v.up_volume / total) * 100)} % av omsättningen på upp- och neddagar (${kind("r4")}: minst 50 %)`,
    },
  ];
}

/** Dagens omsättning hittills mot normalt vid samma tid: "omsättning hittills 1,3× normalt (t.o.m. 09:15)". */
export function todayVolumeText(v: { ratio: number | null; too_low?: boolean; until: string } | null | undefined): string | null {
  if (!v) return null;
  if (v.ratio === null) return `för låg omsättning för jämförelse (t.o.m. ${v.until})`;
  return `omsättning hittills ${pctFmt.format(v.ratio)}× normalt (t.o.m. ${v.until})`;
}

/** RSI(14) och Stoch RSI i kolumnen Ingång: "RSI(14) 72 · Stoch RSI 85/80" (%K/%D), med varning (⚠) när RSI är över
 *  70 eller %K över 80. null utan värden. */
export function momentumText(m: { rsi14: number | null; stoch_k: number | null; stoch_d: number | null; warn: boolean } | null | undefined): {
  text: string; warn: boolean;
} | null {
  if (!m || (m.rsi14 === null && m.stoch_k === null)) return null;
  const n = (v: number | null) => (v === null ? "–" : String(Math.round(v)));
  const stoch = m.stoch_k === null ? "–" : `${n(m.stoch_k)}/${n(m.stoch_d)}`;
  return { text: `RSI(14) ${n(m.rsi14)} · Stoch RSI ${stoch}`, warn: m.warn };
}

/** Rekyldjupen i basen, i tidsordning: "15 % → 8 % → 4 %". */
export function depthsText(depths: readonly number[]): string {
  return depths.map((d) => `${new Intl.NumberFormat("sv-SE", { maximumFractionDigits: d < 10 ? 1 : 0 }).format(d)} %`).join(" → ");
}

/** Kriterierna med ✓ (uppfyllt) eller ✗, i kriteriernas ordning. */
export function criteriaLines(criteria: Record<string, boolean>, texts: Record<string, string>): { ok: boolean; text: string }[] {
  return Object.keys(texts).map((k) => ({ ok: !!criteria[k], text: texts[k] }));
}

/** Avstånd till stoppet: "2,8 % · 1,4 ATR". */
export function riskText(pct: number | null, atr: number | null): string {
  const p = pct === null ? "–" : `${pctFmt.format(pct)} %`;
  return atr === null ? p : `${p} · ${pctFmt.format(atr)} ATR`;
}

/**
 * Andel med 95 % konfidensintervall: "25,5 % (12 av 47; 95 %: 15–40 %)", med ", för få fall" under MIN_CASES;
 * "–" utan fall.
 */
export function ciShareText(k: number, n: number, ci: readonly [number, number] | null | undefined): string {
  if (n === 0) return "–";
  const whole = new Intl.NumberFormat("sv-SE", { maximumFractionDigits: 0 });
  const range = ci ? `; 95 %: ${whole.format(ci[0] * 100)}–${whole.format(ci[1] * 100)} %` : "";
  const share = `${pctFmt.format((k / n) * 100)} % (${k.toLocaleString("sv-SE")} av ${n.toLocaleString("sv-SE")}${range})`;
  return n < MIN_CASES ? `${share}, för få fall` : share;
}

/** Andel av de avgjorda fallen: "48,2 % (27 av 56)", "–" utan avgjorda; "(för få fall)" under MIN_CASES. */
export function decidedShareText(n: number, decided: number): string {
  if (decided === 0) return "–";
  const share = `${pctFmt.format((n / decided) * 100)} % (${n.toLocaleString("sv-SE")} av ${decided.toLocaleString("sv-SE")})`;
  return decided < MIN_CASES ? `${share}, för få fall` : share;
}

/** Snittresultat per avgjort fall (utan courtage): "+0,4 % (+0,15 R)". */
export function netText(pct: number | null, r: number | null): string {
  if (pct === null) return "–";
  const s = (v: number, d: number) =>
    new Intl.NumberFormat("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d, signDisplay: "exceptZero" }).format(v);
  return r === null ? `${s(pct, 1)} %` : `${s(pct, 1)} % (${s(r, 2)} R)`;
}

/** Stöd- eller motståndsnivå: "180,20 (zon, 3 vändningar)" eller "182,39 (20 EMA)"; "–" utan nivå. */
export function srLevelText(
  l: { kind: string; low: number; high: number; touches: number | null } | null | undefined,
  side: "support" | "resistance",
): string {
  if (!l) return "–";
  const edge = side === "support" ? l.high : l.low;
  const what = l.kind === "zon" ? `zon, ${l.touches} ${l.touches === 1 ? "vändning" : "vändningar"}` : l.kind;
  return `${priceText(edge)} (${what})`;
}

/** Avstånd till nivån: "−1,5 % · 0,6 ATR" under kursen, "+3,2 % · 1,4 ATR" över. */
export function srDistText(dist_pct: number | null, dist_atr: number | null, side: "support" | "resistance"): string {
  if (dist_pct === null) return "–";
  const sign = side === "support" && dist_pct > 0 ? "−" : side === "resistance" && dist_pct > 0 ? "+" : "";
  const atr = dist_atr === null ? "" : ` · ${pctFmt.format(dist_atr)} ATR`;
  return `${sign}${pctFmt.format(dist_pct)} %${atr}`;
}

/** Kursen inne i zonen: "inne i motståndszon 302,49–307,95" / "inne i stödzon …"; null annars. */
export function srInsideText(
  l: { kind: string; low: number; high: number; inside?: boolean } | null | undefined,
  side: "support" | "resistance",
): string | null {
  if (!l || !l.inside) return null;
  return `inne i ${side === "support" ? "stödzon" : "motståndszon"} ${priceText(l.low)}–${priceText(l.high)}`;
}

/** Rangen i tabellen: rangen för de `top` första ("1"), annars "–"; poängen som "5 av 6 kriterier". */
export function rankText(rank: number, score: number, total: number, top: number): { main: string; sub: string } {
  return { main: rank <= top ? String(rank) : "–", sub: `${score} av ${total} kriterier` };
}

/** Tooltip med uppfyllda och ej uppfyllda kriterier, i kriteriernas ordning. */
export function rankTitle(criteria: Record<string, boolean>, texts: Record<string, string>): string {
  const keys = Object.keys(texts);
  const yes = keys.filter((k) => criteria[k]).map((k) => texts[k]);
  const no = keys.filter((k) => !criteria[k]).map((k) => texts[k]);
  return [
    `Uppfyllda kriterier (${yes.length} av ${keys.length}): ${yes.length ? yes.join("; ") : "inga"}.`,
    no.length ? `Inte uppfyllda: ${no.join("; ")}.` : "",
    "Räknat på gårdagens stängning.",
  ].filter(Boolean).join(" ");
}

/** Avstånd i R: "2,4 R"; "–" utan värde. */
export function rText(r: number | null | undefined): string {
  return r === null || r === undefined ? "–" : `${pctFmt.format(r)} R`;
}

/** Närmaste motstånd i strategins R (scripts/ranking.py room_r, samma R som stoppet, 2R och rangkriteriet):
 *  "1,4 R", "inget inom 120 d" utan motstånd; "–" utan mätvärden (äldre filer). */
export function resistanceRText(m: { room_r: number | null; has_resistance: boolean } | null | undefined): string {
  if (!m) return "–";
  return m.has_resistance ? rText(m.room_r) : "inget inom 120 d";
}

/** Stoppet under närmaste stöd som alternativ stoppnivå, med avståndet från referensen (triggernivån vid
 *  vändsignal) i procent, inget eget R: "alt. stopp under stöd 97,35 (0,8 %)"; null utan nivå. */
export function altStopText(ref: number, stop: number | null | undefined): string | null {
  if (stop === null || stop === undefined || !(ref > 0)) return null;
  return `alt. stopp under stöd ${priceText(stop)} (${pctFmt.format(((ref - stop) / ref) * 100)} %)`;
}

/** Varför ett noterat bolag saknas i tabellen: "Yahoo saknar kursdata" eller "för kort kurshistorik (40 dagar)". */
export function missingText(m: { reason: string; bars: number }): string {
  return m.reason === "no_data" ? "Yahoo saknar kursdata" : `för kort kurshistorik (${m.bars} handelsdagar)`;
}

/** Status i dag för en pullback-kandidat (scripts/bollinger.py TODAY_STATUS). Beskrivande, inga uppmaningar. */
export const TODAY_STATUS: Record<string, string> = {
  waiting: "Väntar på trigger",
  triggered: "Trigger bruten",
  pivot_broken: "Pivot bruten",
  pivot_broken_low_vol: "Pivot bruten, låg volym",
  pivot_broken_no_vol: "Pivot bruten, volym saknas",
  late: "Sen: mer än 1R över trigger",
  below_ma50: "Ogiltig: under 50 MA",
  base_broken: "Basen bruten nedåt",
  below_stop: "Ogiltig: under stopp",
  // Översåld med bekräftelse (scripts/bollinger.py oversald_day_status); sist så att övriga strategiers ordning består.
  os_waiting: "Under gårdagens high",
  reversal_intraday: "Vändning under dagen, väntar på stöd, volym eller divergens",
  confirmed_intraday: "Bekräftad under dagen",
};

/** Ogiltig i dag (under stoppet, under 50 MA eller basen bruten nedåt): sorteras sist i strategin. */
export function todayInvalid(status: string | null | undefined): boolean {
  return status === "below_stop" || status === "below_ma50" || status === "base_broken";
}

/** Sorteringsvärde för kolumnen Status i dag, i TODAY_STATUS ordning: väntar 0, trigger bruten 1, pivot bruten 2–4,
 *  sen 5, under 50 MA 6, basen bruten nedåt 7, under stopp 8. */
export function todayOrder(status: string | null | undefined): number | null {
  const i = status ? Object.keys(TODAY_STATUS).indexOf(status) : -1;
  return i < 0 ? null : i;
}

/** Cellens rader: statusen, tiden då triggern först sågs ("trigger sedd kl. 09:20"), och dagens kurser. */
export function todayLines(t: { status: string; trigger_seen_at: string | null; high: number; low: number; price: number; checked_at: string }): {
  main: string; seen: string | null; prices: string;
} {
  return {
    main: TODAY_STATUS[t.status] ?? t.status,
    seen: t.trigger_seen_at && !todayInvalid(t.status)
      ? `trigger sedd ${bollingerSourceText(t.trigger_seen_at)}` : null,
    prices: `high ${priceText(t.high)} · low ${priceText(t.low)} · senast ${priceText(t.price)} · ${bollingerSourceText(t.checked_at)}`,
  };
}

/** Läget mellan Bollingerbanden (%B, 0 = undre bandet, 1 = övre): "%B 0,75"; "–" utan värde. */
export function pctBText(b: number | null | undefined): string {
  return b === null || b === undefined
    ? "–"
    : `%B ${new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(b)}`;
}

/** Avståndet från kursen till övre bandet i R: "1,2 R kvar", "0,4 R över", "vid bandet"; "–" utan värde. */
export function upperRText(r: number | null | undefined): string {
  if (r === null || r === undefined) return "–";
  if (Math.abs(r) < 0.05) return "vid bandet"; // avrundas till 0,0 R
  return r > 0 ? `${pctFmt.format(r)} R kvar` : `${pctFmt.format(-r)} R över`;
}

/** Var Bollingerläget kommer ifrån: "kl. 13:20" (kontrollen under dagen) eller "stängning" (gårdagens). */
export function bollingerSourceText(checkedAt: string | null | undefined): string {
  if (!checkedAt) return "stängning";
  const t = new Date(checkedAt).toLocaleTimeString("sv-SE", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Stockholm" });
  return `kl. ${t}`;
}

/** Nivåns slag kort: "zon, 3 vändn." eller "20 EMA". */
export function srKindText(l: { kind: string; touches: number | null }): string {
  return l.kind === "zon" ? `zon, ${l.touches} vändn.` : l.kind;
}

/** Etikettens text i tabellen: golden och death cross med dagar sedan korsningen, "Golden cross (3 d)". */
export function chipText(label: string, name: string, crossDays: number | null | undefined): string {
  if ((label === "golden-cross" || label === "death-cross") && crossDays !== null && crossDays !== undefined) {
    return `${name} (${crossDays === 0 ? "i går" : `${crossDays} d`})`;
  }
  return name;
}

/** Utvärderingen (scripts/swing_eval.py): kännetecknets text utan prefix ("Strategi: Pullback i trend" → "Pullback i trend"). */
/** Kollegornas utfall: "+0,3 pe · 52,0 % (312 av 600; 95 %: 48–56 %)" (snittet och andelen åt händelsens håll), "–" utan fall. */
export function eventOutcomeText(s: { n: number; mean_pp: number | null; same_dir: number; ci: readonly [number, number] | null } | undefined): string {
  if (!s || s.n === 0 || s.mean_pp === null) return "–";
  const pp = new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" })
    .format(s.mean_pp).replace("-", "−");
  return `${pp} pe · ${ciShareText(s.same_dir, s.n, s.ci)}`;
}

/** Bekräftelsen "Stigande stängningar med ökande volym" (scripts/rising.py) som rad med ✓/✗; null utan värde. */
export function risingLine(rv: { ok: boolean; up_days: number } | null | undefined): { ok: boolean; text: string } | null {
  if (!rv) return null;
  return { ok: rv.ok, text: `Stigande stängningar med ökande volym (${rv.up_days} av 3 dagar upp; information, ingår inte i rangen)` };
}

/** A-lägets krav med ✓/✗ (och ? när rapportkalendern saknas) och mätvärdena, för title-texten. */
export function aLevelLines(
  a: { criteria: Record<string, boolean | null>; measures: Record<string, unknown> } | null | undefined,
  texts: Record<string, string>,
): string[] {
  if (!a) return [];
  const m = a.measures as { up6m_pct: number | null; vs_52w_pct: number | null; vs_record_pct: number | null;
    drop_pct: number | null; drop_days: number; volume_ratio: number | null };
  const pct = (v: number | null) =>
    v === null ? "–" : `${new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" }).format(v).replace("-", "−")} %`;
  const x = (v: number | null) => (v === null ? "–" : `${new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v)}×`);
  const detail: Record<string, string> = {
    upp_6m: pct(m.up6m_pct),
    under_toppar: `${pct(m.vs_52w_pct)} mot 52v-högsta, ${pct(m.vs_record_pct)} mot rekordnivån`,
    nedgang: `${pct(m.drop_pct)} på ${m.drop_days} ${m.drop_days === 1 ? "dag" : "dagar"}`,
    lagre_volym: `omsättningen ${x(m.volume_ratio)} snittet före`,
    ingen_rapport: a.criteria.ingen_rapport === null ? "rapportkalendern saknas" : "",
  };
  return Object.entries(a.criteria).map(([k, ok]) =>
    `${ok === null ? "?" : ok ? "✓" : "✗"} ${texts[k] ?? k}${detail[k] ? ` (${detail[k]})` : ""}`);
}

/** Kursens läge mot en toppnivå (scripts/peaks.py). */
export interface PeakFlag {
  kind: "52v" | "rekord"; status: "nära" | "ny"; dist_pct: number; level: number; level_day: string | null;
}

/** Flaggorna som text: "⚠ Nära 52v-högsta −1,2 %", "⚠ Ny rekordnivå +0,8 %". 52v-flaggan utelämnas när
 *  rekordflaggan har samma status (rekordnivån är minst lika hög, så den säger samma sak). */
export function peakTexts(flags: readonly PeakFlag[] | null | undefined): string[] {
  if (!flags?.length) return [];
  const rec = flags.find((f) => f.kind === "rekord");
  const pct = (v: number) =>
    new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" })
      .format(v).replace("-", "−");
  return [...flags]
    .filter((f) => !(f.kind === "52v" && rec && rec.status === f.status))
    .sort((a, b) => (a.kind === "rekord" ? -1 : 1) - (b.kind === "rekord" ? -1 : 1))
    .map((f) => `⚠ ${f.status === "ny" ? "Ny" : "Nära"} ${f.kind === "52v" ? "52v-högsta" : "rekordnivå"} ${pct(f.dist_pct)} %`);
}

/** Andelen som gick tillbaka (inte åt händelsens håll) med snittet: "2 av 3 gick tillbaka (95 %: …) · −0,4 pe";
 *  "–" utan fall. */
export function backShareText(s: { n: number; mean_pp: number | null; same_dir: number; ci: readonly [number, number] | null } | undefined): string {
  if (!s || s.n === 0 || s.mean_pp === null) return "–";
  const back = s.n - s.same_dir;
  const ci = s.ci ? ` (95 %: ${Math.round((1 - s.ci[1]) * 100)}–${Math.round((1 - s.ci[0]) * 100)} %)` : "";
  const pp = new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" })
    .format(s.mean_pp).replace("-", "−");
  return `${back} av ${s.n} gick tillbaka${ci} · ${pp} pe`;
}

/** Förklaringen (title) till flaggorna: nivåerna och dagarna. */
export function peakTitle(flags: readonly PeakFlag[] | null | undefined): string {
  if (!flags?.length) return "";
  const lvl = new Intl.NumberFormat("sv-SE", { maximumFractionDigits: 2 });
  return flags
    .map((f) => `${f.kind === "52v" ? "52v-högsta" : "Rekordnivå"} ${lvl.format(f.level)}${f.level_day ? ` (${f.level_day})` : ""}`)
    .join("; ") + ". Stängningen mot högsta stängningen före dagen; nära = högst 3 % under. Information, påverkar inte rangen.";
}

/** Händelsens rörelse: "+9,9 pe mot index (3,9 ATR)". */
export function eventMoveText(vsIndexPp: number, atrMult: number): string {
  const f = (v: number, sign: boolean) =>
    new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: sign ? "exceptZero" : "auto" })
      .format(v).replace("-", "−");
  return `${f(vsIndexPp, true)} pe mot index (${f(atrMult, false)} ATR)`;
}

export function evalName(key: string, texts: Record<string, string>): string {
  const t = texts[key] ?? key;
  return t.replace(/^(Strategi|Etikett|Sektor|Veckosignal): /, "");
}

/** Procentenheter med tecken: "+1,2 pe", "−0,4 pe"; "–" utan värde. */
export function ppText(v: number | null | undefined): string {
  if (v === null || v === undefined) return "–";
  return `${new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" }).format(v)} pe`;
}

/** Utvärderingens kännetecken för en rad i "Gårdagens bästa rörelser": RSI, Stoch RSI, stöd och motstånd i R,
 *  omsättning, rapport. */
export function evalTraits(r: {
  rsi14: number | null; stoch_k: number | null; support_r: number | null; resistance_r: number | null;
  volume_ratio: number | null; report_5d: boolean;
}): string[] {
  const one = new Intl.NumberFormat("sv-SE", { maximumFractionDigits: 1 });
  const out: string[] = [];
  if (r.rsi14 !== null) out.push(`RSI(14) ${one.format(r.rsi14)}`);
  if (r.stoch_k !== null) out.push(`Stoch RSI ${one.format(r.stoch_k)}`);
  if (r.volume_ratio !== null) out.push(`omsättning ${one.format(r.volume_ratio)}× snittet`);
  if (r.support_r !== null) out.push(`stöd ${one.format(r.support_r)} R`);
  if (r.resistance_r !== null) out.push(`motstånd ${one.format(r.resistance_r)} R`);
  if (r.report_5d) out.push("rapport senaste 5 dagarna");
  return out;
}

/** Filtret i biblioteket med lyckade fall: strategi ("" = alla, "stark" = starka signaler), sektor och läge. */
export interface CaseFilter { strategy: string; sector: string; regime: string }

/** Passar ett fall filtret? (strategier, starka signaler, sektor, läge) */
export function caseMatches(c: { strategies: string[]; strong: boolean; sector: string | null; regime: string | null },
  f: CaseFilter): boolean {
  if (f.strategy === "stark" ? !c.strong : f.strategy !== "" && !c.strategies.includes(f.strategy)) return false;
  if (f.sector !== "" && c.sector !== f.sector) return false;
  return f.regime === "" || c.regime === f.regime;
}

/** Lyckade och avgjorda uppgångar för ett filter, ur utvärderingens cases_index. */
export function successCount(index: readonly [string, string[], boolean, string | null, string | null, string][],
  f: CaseFilter): { successes: number; cases: number } {
  let successes = 0;
  let cases = 0;
  for (const [, strategies, strong, sector, regime, status] of index) {
    if (!caseMatches({ strategies, strong, sector, regime }, f)) continue;
    cases++;
    if (status === "lyckad") successes++;
  }
  return { successes, cases };
}

/** Utvärderingens andelar (scripts/swing_eval.py _rates). */
export interface OutcomeRates { cases: number; successes: number; bad: number; share: number | null; bad_share: number | null }

const wholePct = (v: number | null) => (v === null ? "–" : `${new Intl.NumberFormat("sv-SE", { maximumFractionDigits: 0 }).format(v * 100)} %`);

/** Varningsmarkeringen vid en kandidat: "⚠ RSI(14) 28" när RSI(14) är högst gränsen, annars null. Utesluter inget. */
export function rsiWarnText(rsi14: number | null | undefined, limit: number): string | null {
  return rsi14 !== null && rsi14 !== undefined && rsi14 <= limit ? `⚠ RSI(14) ${Math.round(rsi14)}` : null;
}

/** Sektorns utfall senaste 4 veckorna: "sektorn 4 v: lyckade 20 % · dåliga 35 % (24 uppgångar)"; null utan fall. */
export function sectorOutcomeText(r: OutcomeRates | null | undefined): string | null {
  if (!r || r.cases === 0) return null;
  return `sektorn 4 v: lyckade ${wholePct(r.share)} · dåliga ${wholePct(r.bad_share)} (${r.cases} ${r.cases === 1 ? "uppgång" : "uppgångar"})`;
}

/** En veckas utfall med pil mot veckan före: "v. 45: lyckade 14 % ↓ · dåliga 19 % ↓ (104)". */
export function weeklyOutcomeText(w: OutcomeRates & { week: string; share_arrow: string | null; bad_arrow: string | null }): string {
  const arrow = (a: string | null) => (a ? ` ${a}` : "");
  return `v. ${Number(w.week.slice(-2))}: lyckade ${wholePct(w.share)}${arrow(w.share_arrow)} · dåliga ${wholePct(w.bad_share)}${arrow(w.bad_arrow)} (${w.cases})`;
}

/** Rotationer: en förändring i postens enhet: "+1,2 pe", "+9,6 rp", "−3,9 %"; "–" utan värde. */
export function rotationChangeText(v: number | null | undefined, unit: "pe" | "bp" | "pct"): string {
  if (v === null || v === undefined) return "–";
  const f = new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" });
  return `${f.format(v)} ${unit === "pe" ? "pe" : unit === "bp" ? "rp" : "%"}`;
}


/** Mitt mål i Swing (inställningen "mål i %", standard GOAL_DEFAULT_PCT): information, påverkar inte rangen. */
export const GOAL_DEFAULT_PCT = 2;

/** En kandidats nivåer för målet: strategins referens och stopp, och närmaste motstånd och stöd (scripts/levels.py). */
export interface GoalInput {
  ref: number;
  stop: number;
  resistance: { low: number; high: number; inside?: boolean } | null;
  support: { low: number; high: number } | null;
}

export interface GoalInfo {
  /** Kursnivån för målet: referensen × (1 + mål %). */
  target: number;
  /** "before" = målet nås före (under eller vid) närmaste motstånd, "after" = efter, null = inget motstånd. */
  vsResistance: "before" | "after" | null;
  resistanceEdge: number | null;
  /** Avståndet till stoppet i procent av referensen. */
  stopPct: number;
  /** Målet i procent genom avståndet till stoppet (1 = 1:1). */
  ratio: number | null;
  /** Stoppet som skulle ge 1:1: referensen × (1 − mål %). */
  stop1to1: number;
  /** true = 1:1-stoppet ligger under närmaste stöd (under stödets nedre kant), false = inte, null = inget stöd. */
  stop1to1BelowSupport: boolean | null;
}

/** Målet för en kandidat. Motståndets kant som i rangen (scripts/levels.py resistance_edge): övre kanten när kursen
 *  ligger inne i zonen, annars nedre. */
export function goalInfo(g: GoalInput, goalPct: number): GoalInfo | null {
  if (!(g.ref > 0) || !(g.stop > 0) || !(goalPct > 0)) return null;
  const target = g.ref * (1 + goalPct / 100);
  const edge = g.resistance ? (g.resistance.inside ? g.resistance.high : g.resistance.low) : null;
  const stopPct = ((g.ref - g.stop) / g.ref) * 100;
  const stop1to1 = g.ref * (1 - goalPct / 100);
  return {
    target,
    vsResistance: edge === null ? null : target <= edge ? "before" : "after",
    resistanceEdge: edge,
    stopPct,
    ratio: stopPct > 0 ? goalPct / stopPct : null,
    stop1to1,
    stop1to1BelowSupport: g.support ? stop1to1 < g.support.low : null,
  };
}

/** Cellens rader för målet: "Mål 2 %: 105,30", motståndet, "2 % mål mot 5,8 % stopp = 0,34" och 1:1-stoppet. */
export function goalLines(info: GoalInfo, goalPct: number, support: { low: number; high: number } | null): string[] {
  const pct = new Intl.NumberFormat("sv-SE", { maximumFractionDigits: 1 });
  const ratio = new Intl.NumberFormat("sv-SE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const zone = (z: { low: number; high: number }) =>
    z.low === z.high ? priceText(z.low) : `${priceText(z.low)}–${priceText(z.high)}`;
  return [
    `Mål ${pct.format(goalPct)} %: ${priceText(info.target)}`,
    info.vsResistance === null ? "inget motstånd inom 120 dagar"
      : `${info.vsResistance === "before" ? "före" : "efter"} närmaste motstånd (${priceText(info.resistanceEdge)})`,
    info.ratio === null ? "stoppet ligger inte under referensen"
      : `${pct.format(goalPct)} % mål mot ${pct.format(info.stopPct)} % stopp = ${ratio.format(info.ratio)}`,
    `Stopp för 1:1: ${priceText(info.stop1to1)}, ${info.stop1to1BelowSupport === null ? "inget stöd inom 120 dagar"
      : `${info.stop1to1BelowSupport ? "under" : "inte under"} närmaste stöd (${zone(support!)})`}`,
  ];
}
