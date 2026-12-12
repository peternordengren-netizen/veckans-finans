/**
 * Läser veckofiler, kursfiler och sektorlistan vid byggtid.
 *
 * Läge "mock" (astro dev/build --mode mock) läser data/mock/, annars data/weeks/
 * och data/prices/. Rådata och evidence-fältet läses aldrig in i sidan:
 * toWeekView plockar bara ut de fält som visas. Undantag: Handelsbanken-sammanfattningarna i data/raw/hb/, som är
 * egna sammanfattningar (inga källtexter), loadHbSummaries.
 */
import type { HbSummary } from "./hb";
import type { PolicyDecision } from "./policyRate";
import type { PeakFlag } from "./swing";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const DATA = join(process.cwd(), "data");
const IS_MOCK = import.meta.env.MODE === "mock";
const WEEKS_DIR = IS_MOCK ? join(DATA, "mock", "weeks") : join(DATA, "weeks");
const PRICES_DIR = IS_MOCK ? join(DATA, "mock", "prices") : join(DATA, "prices");
const ANALYSIS_DIR = IS_MOCK ? join(DATA, "mock", "analysis") : join(DATA, "analysis");
const CALENDAR_DIR = IS_MOCK ? join(DATA, "mock", "calendar") : join(DATA, "calendar");
const SIGNALS_DIR = IS_MOCK ? join(DATA, "mock", "signals") : join(DATA, "signals");
const MORNING_DIR = IS_MOCK ? join(DATA, "mock", "morning") : join(DATA, "morning");
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const UPDATE_RE = /^\d{4}-\d{2}-\d{2}T\d{4}$/;

// Morgonrapporten (scripts/morning.py, schema/morning.schema.json).
export interface MorningChange {
  ticker: string;
  name: string;
  holder?: string;
  start_pct: number;
  end_pct: number;
  change_pp: number;
}
export interface MorningReport {
  date: string;
  generated_at: string;
  /** Riksbankens senaste räntebeslut (saknas i äldre filer). */
  policy_decision?: PolicyDecision | null;
  news_since: string;
  reports_today: (CalendarEvent & { kind: "rapport" | "stämma" })[];
  news: { ticker: string; name: string; report_today: boolean; items: { published: string; title: string; url: string; source: string; quote?: string; summary?: string; manual?: boolean }[] }[];
  insider: { threshold_sek: number; days: string[]; days_missing: string[]; companies: InsiderCompany[] };
  /** Bara i äldre morgonrapporter (blankning räknas inte sedan 2026-11-11). */
  short?: { available: boolean; error?: boolean; note: string | null; from_as_of: string | null; to_as_of: string | null; positions: MorningChange[]; aggregate: MorningChange[] };
  price: {
    /** Dagsdatans eget datum (scripts/signals.py data_day), aldrig ett antaget. */
    day: string | null;
    /** Förra handelsdagen; skiljer den sig från day visas en varning (saknas i äldre filer). */
    expected_day?: string;
    /** Bolag med kursrad för day respektive expected_day, av bolagen med kurser (saknas i äldre filer). */
    coverage?: { with_day: number; with_expected: number; of: number };
    index_change_pct: number | null;
    thresholds: { volume_ratio: number; near_52w_pct: number };
    companies: { ticker: string; name: string; change_pct: number | null; relative_pp: number | null; volume_ratio: number | null; from_high_pct: number | null; from_low_pct: number | null; signals: ("omsättning" | "52v-högsta" | "52v-lägsta")[] }[];
  };
  errors: string[];
}

/**
 * Claudes användningsgräns nådd i en schemalagd körning (scripts/claude_status.py skriver
 * data/status/claude-limit.json och tar bort den när Claude kört igen), eller null.
 */
export function loadClaudeLimit(): { resetAt: string | null; source: string } | null {
  const path = join(DATA, "status", "claude-limit.json");
  if (!existsSync(path)) return null;
  try {
    const raw = readJson<{ reset_at: string | null; source: string }>(path);
    return { resetAt: raw.reset_at ?? null, source: raw.source };
  } catch {
    return null;
  }
}

/**
 * Claude utloggad i de schemalagda körningarna (scripts/claude_status.py skriver data/status/claude-auth.json och tar
 * bort den när Claude kört igen), eller null.
 */
export function loadClaudeAuth(): { since: string; source: string } | null {
  const path = join(DATA, "status", "claude-auth.json");
  if (!existsSync(path)) return null;
  try {
    const raw = readJson<{ since: string; source: string }>(path);
    return { since: raw.since, source: raw.source };
  } catch {
    return null;
  }
}

/**
 * När Claudes inloggning går ut (loginExpiresAt ur `claude auth status`, scripts/claude_status.py login skriver
 * data/status/claude-login.json), eller null.
 */
export function loadClaudeLogin(): { expiresAt: string; warnDays: number } | null {
  const path = join(DATA, "status", "claude-login.json");
  if (!existsSync(path)) return null;
  try {
    const raw = readJson<{ expires_at: string | null; warn_days?: number }>(path);
    return raw.expires_at ? { expiresAt: raw.expires_at, warnDays: raw.warn_days ?? 7 } : null;
  } catch {
    return null;
  }
}

// Swing (scripts/swing.py, schema/swing.schema.json) och historiken per etikett (scripts/swing_history.py).
const SWING_DIR = IS_MOCK ? join(DATA, "mock", "swing") : join(DATA, "swing");
export interface SwingRow {
  ticker: string;
  name: string;
  sector: string | null;
  day: string;
  ma20_pct: number;
  ma50_pct: number;
  rsi2: number | null;
  rsi14: number | null;
  atr_pct: number | null;
  volume_ratio: number | null;
  report_published: string | null;
  days_since_report: number | null;
  report_verdict: string | null;
  /** Läget mot 52v-högsta och rekordnivån (scripts/peaks.py): information, ingen påverkan på rang; saknas i äldre filer. */
  peaks?: PeakFlag[];
  /** Bara i äldre swingfiler (blankning räknas inte sedan 2026-11-11). */
  short_pct?: number | null;
  /** Pullback i trend (scripts/pullback.py): tillståndet och nivåerna vid träff; saknas i äldre filer.
   *  bollinger: läget mot Bollingerbanden, gårdagens stängning eller (checked_at satt) senaste kontrollen i dag.
   *  today: status i dag ur senaste Bollingerkontrollen (saknas före dagens första kontroll). */
  pullback?: {
    state: PullbackState | null; levels: PullbackLevels | null; bollinger?: PullbackBollinger; rank?: PullbackRank;
    /** A-läget (saknas i äldre filer, null med för kort historik). */
    a_level?: PullbackALevel | null;
    /** Stigande stängningar med ökande volym (scripts/rising.py); information, saknas i äldre filer. */
    rising_volume?: RisingVolume | null;
    today?: PullbackToday;
  };
  /** Rekyl efter Bollingerutbrott (scripts/bbrekyl.py): nivåerna vid träff, läget mot banden, rangen och status i dag
   *  (som pullback); saknas i äldre filer. */
  bbrekyl?: {
    levels: BbrekylLevels | null; bollinger?: PullbackBollinger; rank?: BbrekylRank; today?: PullbackToday;
    /** Stigande stängningar med ökande volym (scripts/rising.py); information, saknas i äldre filer. */
    rising_volume?: RisingVolume | null;
  };
  /** Momentum-utbrott (VCP, scripts/vcp.py): måtten, och vid träff nivåerna, Bollingerläget, rangen och status i dag;
   *  saknas i äldre filer. */
  vcp?: {
    state: VcpState | null; levels: VcpLevels | null; bollinger?: PullbackBollinger;
    rank?: { rank: number; score: number; criteria: Record<string, boolean> }; today?: PullbackToday;
  };
  /** Översåld med bekräftelse (scripts/oversald.py): bara för bolag som är översålda i fönstret; saknas annars. */
  oversald?: OversaldPart;
  /** RSI(14) och Stoch RSI (3, 3, 14, 14) med varning för kandidaterna i strategierna (scripts/momentum.py); gårdagens
   *  stängning eller (checked_at satt) senaste kontrollen i dag. Null/saknas för övriga och i äldre filer. */
  momentum?: SwingMomentum | null;
  /** Senaste korsningen mellan 50 och 200 dagars MA de senaste 10 dagarna, och dagar sedan (saknas i äldre filer). */
  ma_cross?: "golden" | "death" | null;
  ma_cross_days?: number | null;
  /** Stöd och motstånd (scripts/levels.py); null utan ATR, saknas i äldre filer. */
  sr?: SupportResistance | null;
  labels: string[];
}
export interface SrLevel {
  kind: "zon" | "20 EMA" | "50 MA" | "200 MA";
  low: number;
  high: number;
  mid: number;
  /** Antal vändningar i zonen (null för medelvärdena). */
  touches: number | null;
  bottoms: number | null;
  tops: number | null;
  dist_pct: number | null;
  dist_atr: number | null;
  /** Stängningen ligger inne i zonen; för motstånd räknas R då till övre kanten (saknas i äldre filer). */
  inside?: boolean;
}
export interface SupportResistance {
  support: SrLevel | null;
  resistance: SrLevel | null;
  /** Gårdagens high. */
  trigger: number;
  /** Stödets nedre kant minus 0,1 ATR: en alternativ stoppnivå (visas i procent, inget eget R). */
  stop: number | null;
  /** Bara i äldre filer (ett eget R på stoppet under stödet); visas inte. Fliken har ett enda R, strategins. */
  resistance_r?: number | null;
}
/** Ett noterat bolag utan rad i Swing (scripts/swing.py "missing"). */
export interface SwingMissing {
  ticker: string;
  name: string;
  /** no_data: Yahoo saknar kursdata; short_history: för kort historik (bars dagar). */
  reason: "no_data" | "short_history";
  bars: number;
}
/** Ett avnoterat bolag (instruments.csv), som hoppas över i Swing. */
export interface SwingDelisted {
  ticker: string;
  name: string;
  last_day: string;
  source: string;
}
export interface PullbackState {
  open: number; high: number; low: number; close: number; prev_open: number; prev_close: number;
  ema20: number; ma50: number; ma200: number;
}
export interface PullbackLevels {
  level: "ema20" | "ma50";
  level_value: number;
  signal: "hammer" | "engulfing" | null;
  /** Gårdagens high vid vändsignal, annars null. */
  trigger: number | null;
  ref: number;
  stop: number;
  risk_pct: number | null;
  risk_atr: number | null;
  top: number;
  r2: number;
  r3: number;
}
/** Måtten i Momentum-utbrott (VCP) (scripts/vcp.state). */
export interface VcpState {
  /** Dagens öppning (referensen vid Utbrott); saknas i filer före 2026-11-11. */
  open?: number;
  close: number; high: number; low: number;
  /** Stoppet enligt föregående dags bas (Basen bruten nedåt); saknas i filer före 2026-11-11. */
  prev_stop?: number | null;
  /** RS-percentil 0–99 mot listans bolag. */
  rs_pct: number;
  ma50: number; ma150: number; ma200: number; ma200_prev: number; low52: number; high52: number;
  base_days: number; pivot: number;
  contractions: { peak: number; trough: number; depth_pct: number; peak_ago: number; trough_ago: number }[];
  volume: number; volume_avg50: number; vol_dry: number; vol_avg: number; atr_dry: number; atr_avg: number;
}
/** Nivåerna i Momentum-utbrott (VCP) (scripts/vcp.levels). */
export interface VcpLevels {
  ref: number;
  /** Pivoten vid "Nära pivot", annars null (utbrottet har redan skett). */
  trigger: number | null;
  pivot: number; stop: number; stop_under_pivot_pct: number; risk_pct: number | null; risk_atr: number | null;
  /** 3R. */
  target: number;
  pivot_dist_pct: number; volume_ratio: number | null; depths: number[]; base_weeks: number;
}
export interface SwingMomentum {
  rsi14: number | null;
  stoch_k: number | null;
  stoch_d: number | null;
  /** RSI(14) över 70 eller Stoch RSI %K över 80. */
  warn: boolean;
  /** Tiden för kontrollen under dagen; saknas för gårdagens stängning. */
  checked_at?: string;
}
/** Nivåerna i Rekyl efter Bollingerutbrott (scripts/bbrekyl.levels). */
export interface BbrekylLevels {
  /** Nivån gårdagens low nådde: mittbandet, 20 EMA eller mellan dem. */
  level: "mid" | "ema20" | "mellan";
  signal: "hammer" | "engulfing" | null;
  trigger: number | null;
  ref: number;
  stop: number;
  risk_pct: number | null;
  risk_atr: number | null;
  /** Utbrottets högsta high och avståndet dit i R. */
  target: number;
  target_r: number;
  r2: number;
  r3: number;
  breakout: {
    day: string; days_ago: number; close: number; upper: number; low: number; volume_ratio: number;
    /** Utbrottsdagen var reaktionsdag för en rapport, med utfallet mot förväntan (verdict null = okänt). */
    report: { published: string; verdict: string | null } | null;
  };
  /** Lägre snittomsättning under rekylen än på utbrottsdagen. */
  lower_volume: boolean;
  /** Volymvillkoren r1–r4 med siffrorna (saknas i äldre filer). */
  volume?: {
    breakout_ratio: number; r1: boolean; red_days: number; red_max_ratio: number | null; r2: boolean;
    rekyl_avg_ratio: number | null; r3: boolean; up_volume: number; down_volume: number; r4: boolean;
  };
}
export interface BbrekylRank {
  rank: number;
  score: number;
  criteria: Record<string, boolean>;
  measures: {
    signal: boolean; r1?: boolean; r3?: boolean; r4?: boolean; room_r: number | null; has_resistance: boolean;
    upper_r: number | null; stop_atr: number | null; ma50_change_pct: number | null;
  };
}
/** Översåld med bekräftelse för ett bolag (scripts/oversald.py), med kontrollens läge och status i dag. */
export interface OversaldPart {
  state: {
    first_oversold: string; last_oversold: string; top: number; top_day: string; low: number; low_day: string;
    open: number; high: number; low_today: number; close: number; prev_open: number; prev_high: number;
    prev_close: number; rsi2: number | null; rsi14: number | null; ma20: number | null; ma50: number | null; ma200: number;
  };
  confirmations: Record<string, boolean | null>;
  confirmed: boolean;
  levels: {
    trigger: number; ref: number; stop: number; risk_pct: number | null; risk_atr: number | null; ma20: number | null;
    r2: number | null; resistance: number | null; resistance_kind: string | null; resistance_r: number | null;
  };
  labels: string[];
  bollinger?: PullbackBollinger;
  today?: PullbackToday;
  /** Nyhetskontrollen (data/oversald/news.json, scripts/oversald_news.py); saknas när den inte gjorts än. */
  news?: OversaldNews | null;
  /** Föll med kollega: negativa händelser i sektorn sedan fallet började där bolaget föll med utan egen nyhet
   *  (saknas i äldre filer). */
  peer_fall?: { day: string; event_ticker: string; event_name: string; event_vs_index_pp: number; vs_index_pp: number }[];
}
/** Nyhetskontrollen för ett bolag i Översåld med bekräftelse: pressmeddelandena sedan fallet började och bedömningen
 *  (Claudes tolkning, eller regeln när inga pressmeddelanden finns); null innan bedömningen gjorts. */
export interface OversaldNews {
  id: string; top_day: string; news_since: string;
  news: { published: string; title: string; url: string; source: string }[];
  judgement: { class: "ingen negativ nyhet" | "negativ nyhet"; reason: string; label: string; source: "claude" | "regel" } | null;
}
/** Stigande stängningar med ökande volym (scripts/rising.py). */
export interface RisingVolume {
  ok: boolean; up_days: number; up_volume_min: number | null; decline_volume: number | null; avg20: number;
}
/** Utvärderingens jämförelse för A-läget: andel lyckade och dåliga, och snittet mot index efter 5 dagar. */
export interface PullbackAEval {
  cases: number; successes: number; bad: number; share: number | null; ci: [number, number] | null;
  bad_share: number | null; bad_ci: [number, number] | null; vs_index_5: number | null; n5: number;
}
/** A-läget i Pullback i trend (scripts/pullback.py a_level): ok när alla krav är uppfyllda; påverkar inte rangen. */
export interface PullbackALevel {
  ok: boolean;
  criteria: Record<string, boolean | null>;
  measures: {
    up6m_pct: number | null; vs_52w_pct: number | null; vs_record_pct: number | null; record_source: string;
    drop_pct: number | null; drop_days: number; top_day: string; volume_ratio: number | null;
  };
}
/** Rangordningen bland kandidaterna (scripts/ranking.py): flest uppfyllda kriterier först. */
export interface PullbackRank {
  rank: number;
  score: number;
  criteria: Record<string, boolean>;
  measures: { signal: boolean; room_r: number | null; has_resistance: boolean; support_atr: number | null; upper_r: number | null; stop_atr: number | null; ma50_change_pct: number | null };
}
/** Status i dag för en pullback-kandidat (scripts/bollinger.py day_status), vid kontrollen checked_at. */
export interface PullbackToday {
  high: number;
  low: number;
  /** Senaste kursen vid kontrollen (fördröjd ca 15 minuter). */
  price: number;
  /** Gårdagens high. */
  trigger: number;
  ref: number;
  stop: number;
  ma50: number;
  /** pivot_broken*: Momentum-utbrott (VCP), pivoten bruten med eller utan volymkravet (scripts/bollinger.py). */
  status: "waiting" | "triggered" | "pivot_broken" | "pivot_broken_low_vol" | "pivot_broken_no_vol" | "base_broken" | "late" | "below_stop" | "below_ma50";
  /** Momentum-utbrott (VCP): kandidatens etikett (för Basen bruten nedåt); saknas i äldre kontrollfiler. */
  label?: string | null;
  /** Kontrollen där dagens high först låg över triggernivån, eller null. */
  trigger_seen_at: string | null;
  /** Dagens omsättning hittills mot normalt vid samma tid (bara Rekyl efter Bollingerutbrott; null utan timdata). */
  /** ratio null och too_low: för låg normal omsättning fram till klockslaget för en jämförelse. */
  volume?: { so_far: number; normal: number; ratio: number | null; too_low?: boolean; until: string; days: number } | null;
  checked_at: string;
}
/** En pullback-kandidats läge mot Bollingerbanden (scripts/bollinger.py position). */
export interface PullbackBollinger {
  price: number;
  lower: number;
  upper: number;
  /** (kurs − undre) / (övre − undre): 0 = undre bandet, 1 = övre. */
  pct_b: number | null;
  /** (övre − kurs) / R, R = referens − stopp; negativt över bandet. */
  upper_r: number | null;
  at_upper: boolean;
  /** Tiden för kontrollen under dagen; saknas för gårdagens stängning (swingfilen). */
  checked_at?: string;
}
export interface PullbackSummary {
  cases: number;
  decided: number;
  r2_first: number;
  stop_first: number;
  open: number;
  not_triggered: number;
  r2_share: number | null;
  stop_share: number | null;
  mean_net_pct: number | null;
  mean_net_r: number | null;
}
export interface VcpSummary {
  cases: number; decided: number; r3_first: number; stop_first: number; open: number; not_triggered: number;
  r3_share: number | null; mean_net_pct: number | null; mean_net_r: number | null;
  /** 95 % konfidensintervall (Wilson) för andelen 3R först, [låg, hög]; saknas i äldre filer. */
  r3_ci?: [number, number] | null;
}
export interface SwingStat {
  n: number;
  better: number | null;
  ci: number | null;
  mean: number | null;
}
/** Utfallet för en grupp kollegor (scripts/events.py outcome_stats): rörelsen mot index åt händelsens håll. */
export interface EventOutcome {
  n: number; mean_pp: number | null; median_pp: number | null; same_dir: number; same_dir_share: number | null;
  ci: [number, number] | null;
}
export interface EventPeer {
  ticker: string; name: string; sector: string | null; corr: number; move_pct: number | null;
  vs_index_pp: number | null; own_news: boolean; followed: boolean;
  /** Samma sektor som händelsebolaget (saknas i filer från före 2026-11-25). */
  same_sector?: boolean;
  /** Läget mot 52v-högsta och rekordnivån (scripts/peaks.py); saknas i äldre filer, null utan kurs för dagen. */
  peaks?: PeakFlag[] | null;
}
export interface SwingEvent {
  ticker: string; name: string; sector: string | null; move_pct: number; vs_index_pp: number; atr_pct: number;
  atr_mult: number; direction: "upp" | "ned"; report: boolean;
  news: { published: string; title: string; url: string; source: string }[];
  peers: EventPeer[];
  /** Läget mot 52v-högsta och rekordnivån (scripts/peaks.py); saknas i äldre filer. */
  peaks?: PeakFlag[] | null;
  /** Claudes bedömning av pressmeddelandet (märkt som tolkning), eller null innan den finns. */
  judgement: {
    class: "bolagsspecifik" | "branschgemensam"; reason: string; label: string;
    /** Typen av nyhet, bara för negativa händelser (saknas i äldre filer). */
    news_type?: "vinstvarning" | "sänkt prognos" | "förlorad order" | "rapport under förväntan" | "annat";
  } | null;
}
/** Händelser i sektorn (data/events/<datum>.json, scripts/events.py). */
export interface EventsView {
  date: string; as_of: string; generated_at: string;
  thresholds: { atr_mult: number; atr_days: number; peer_n: number; peer_move_pp: number; corr_days: number; min_overlap: number;
    /** Kollegevillkoret: korrelation minst peer_sector_corr i samma sektor eller peer_any_corr oavsett sektor. */
    peer_sector_corr?: number; peer_any_corr?: number };
  events: SwingEvent[];
}
export interface SwingView {
  date: string;
  /** Dagsdatans eget datum (scripts/signals.py data_day). */
  asOf: string | null;
  /** Förra handelsdagen; skiljer den sig från asOf visas en varning (null i äldre filer). */
  expectedDay: string | null;
  coverage: { with_day: number; with_expected: number; of: number } | null;
  shortAsOf: string | null;
  thresholds: {
    volume_ratio: number; rsi2_low: number; rsi2_high: number; report_days: number;
    /** Pullback i trend (saknas i äldre filer). */
    pullback?: { touch_pct: number; hammer_shadow: number; hammer_upper: number; stop_days: number; top_days: number; trigger_days: number; max_days: number };
    /** Stöd och motstånd (saknas i äldre filer). */
    levels?: { lookback: number; pivot: number; merge_atr: number; stop_buffer_atr: number };
    /** Rangordningen av Pullback-kandidaterna (saknas i äldre filer). */
    ranking?: { resistance_r: number; support_atr: number; bollinger_r: number; stop_atr: number; ma50_days: number; top: number };
    /** Momentum-utbrott (VCP) (saknas i äldre filer). */
    vcp?: {
      rs_min: number; ma200_days: number; above_low_pct: number; below_high_pct: number; base_min_days: number;
      base_max_days: number; swing: number; min_contractions: number; dry_days: number; avg_days: number;
      breakout_volume: number; near_pct: number; max_stop_pct: number;
      /** "high": utbrott när dagens high passerar pivoten (sedan 2026-11-11); saknas = stängningen. */
      breakout_on?: string; target_r: number; trigger_days: number; max_days: number;
      /** Ingen Nära pivot när basen brutits nedåt (sedan 2026-11-11); saknas i äldre filer. */
      base_break?: boolean;
      /** false: ingen etikett "Utbrott" (sedan 2026-11-25); saknas i äldre filer (som hade den). */
      breakout_label?: boolean;
      ranking: { last_contraction_pct: number; rs_strong: number; at_pivot_pct: number; top: number };
    };
    /** Rekyl efter Bollingerutbrott (saknas i äldre filer). */
    bbrekyl?: {
      breakout_days: number; volume_ratio: number; touch_pct: number; bb_period: number; bb_width: number; volume_days: number;
      base_volume_ratio?: number; red_volume_ratio?: number; required_rules?: string[];
      ranking: { target_r: number; bollinger_r: number; stop_atr: number; ma50_days: number; top: number };
    };
  };
  /** Rangordningens kriterier: nyckel och text (tom i äldre filer). */
  rankingCriteria: Record<string, string>;
  /** A-lägets krav (Pullback i trend): nyckel och text; tomt i äldre filer. */
  aLevelCriteria: Record<string, string>;
  /** Rangkriterierna för Rekyl efter Bollingerutbrott (tom i äldre filer). */
  bbrekylCriteria: Record<string, string>;
  /** Rangkriterierna för Momentum-utbrott (VCP) (tom i äldre filer). */
  vcpCriteria: Record<string, string>;
  /** Bekräftelserna i Översåld med bekräftelse: nyckel och text; tomt i äldre filer. */
  oversaldConfirmations: Record<string, string>;
  labels: Record<string, string>;
  /** Strategier i rullistan: namn och etiketterna som räknas som träff (saknas i äldre filer). */
  strategies: Record<string, { name: string; labels: string[] }>;
  rows: SwingRow[];
  /** Noterade bolag utan rad i tabellen, och avnoterade bolag (tomma i äldre filer). */
  missing: SwingMissing[];
  delisted: SwingDelisted[];
  /** Senaste Bollingerkontrollen i dag för swingfilens kandidater (scripts/bollinger.py), eller null. */
  bollingerCheck: { checked_at: string; delay_note: string; candidates: number; rows: number } | null;
  /** Händelser i sektorn för swingfilens datum (data/events/<datum>.json), eller null. */
  events: EventsView | null;
  /** Negativa händelser under dagen ur senaste Bollingerkontrollen samma dag, eller null. */
  intradayEvents: IntradayEvents | null;
  /** Insynsförsäljning utan dålig nyhet (data/insider/cases.json, scripts/insider_sell.py), eller null. */
  insider: InsiderView | null;
  history: {
    /** Händelser i sektorn på kursdata (scripts/events.py history): grov jämförelse utan nyhetsdata. */
    events?: {
      period: { start: string; end: string };
      thresholds: EventsView["thresholds"]; horizons: number[];
      events: number; peers: number; followed: number; events_without_peers?: number;
      groups: Record<"all" | "followed" | "not_followed", Record<string, EventOutcome>>;
      by_direction: Record<"upp" | "ned", Record<"followed" | "not_followed", Record<string, EventOutcome>>>;
      /** Bara negativa händelser: kollegornas rörelse mot index utan teckenvändning (saknas i äldre filer). */
      negative?: {
        events: number; peers: number; followed: number; events_without_peers: number;
        groups: Record<"followed" | "not_followed", Record<string, EventOutcome>>; note: string;
      };
      rough: boolean; note: string;
    };
    /** Översåld med bekräftelse (scripts/oversald.py): rörelsen mot index efter 3 och 5 dagar per bekräftelse, mot
     *  översålda utan bekräftelse (saknas i äldre filer). */
    oversald?: {
      period: { start: string; end: string }; horizons: number[]; periods: number;
      /** Perioder som blev bekräftade (vändning och minst en övrig); saknas i äldre filer. */
      confirmed?: number;
      groups: Record<string, { cases: number } & Record<string, { n: number; better: number | null; ci: number | null; mean: number | null }>>;
      texts: Record<string, string>; note: string;
    };
    /** Insynsförsäljning utan dålig nyhet (scripts/insider_sell.py history): grov jämförelse (saknas i äldre filer). */
    insider?: {
      period: { start: string; end: string }; first_case: string | null; last_case: string | null;
      thresholds: { min_sek: number; move_pp: number; news_before_days: number; news_after_days: number; big_fall_atr: number };
      horizons: number[]; cases: number; with_big_fall: number; companies: number;
      groups: Record<"all" | "without_big_fall" | "with_big_fall", Record<string, EventOutcome>>;
      rough: boolean; note: string;
    };
    /** Momentum-utbrott (VCP): 3R före stoppet och utvecklingen mot index (saknas i äldre filer). */
    vcp?: {
      period: { start: string; end: string };
      thresholds: { max_days: number; trigger_days: number; target_r: number };
      labels: Record<string, VcpSummary>;
      all: VcpSummary;
      forward: Record<string, Record<string, SwingStat & { wilson?: [number, number] | null }>>;
      /** Etiketterna räknade var för sig (ett fall i taget per bolag och etikett); saknas i äldre filer. */
      separate_labels?: boolean;
      note: string;
    };
    /** Rekyl efter Bollingerutbrott: 2R före stoppet och tvärtom (saknas i äldre filer). */
    bbrekyl?: {
      thresholds: { max_days: number; trigger_days: number };
      labels: Record<string, PullbackSummary>;
      all: PullbackSummary;
      /** Volymvillkoren var för sig: grundregeln, ett villkor i taget och alla (saknas i äldre filer). */
      rules?: { description: string; texts: Record<string, string>; strategy?: string } & Record<string, PullbackSummary | string | Record<string, string>>;
    };
    period: { start: string; end: string };
    method: string;
    base: Record<string, SwingStat>;
    labels: Record<string, Record<string, SwingStat>>;
    /** Pullback i trend: 2R före stoppet och tvärtom (saknas i äldre filer). */
    pullback?: {
      thresholds: { max_days: number; trigger_days: number };
      labels: Record<string, PullbackSummary>;
      all: PullbackSummary;
      /** Stöd nära och motstånd minst 2R bort, mot övriga fall; saknas i äldre filer. */
      sr_filter?: { description: string; with: PullbackSummary; without: PullbackSummary };
      /** A-läget (utan rapportkravet) mot övriga fall, med rörelsen mot index; saknas i äldre filer. */
      a_level?: {
        description: string; criteria: Record<string, string>;
        a: PullbackSummary & { vs_index: Record<string, { n: number; better: number | null; ci: number | null; mean: number | null }> };
        others: PullbackSummary & { vs_index: Record<string, { n: number; better: number | null; ci: number | null; mean: number | null }> };
      };
      /** Rangordningen: topp N per dag mot övriga fall, och per poäng; saknas i äldre filer. */
      ranking?: {
        description: string;
        top_n: number;
        days: number;
        days_over_top: number;
        top: PullbackSummary;
        others: PullbackSummary;
        by_score: Record<string, PullbackSummary>;
      };
      /** Samma fall med marknadsfilter (indexet över sitt 50- och 200-dagars MA); saknas i äldre filer. */
      market_filter?: {
        description: string;
        days_up: number;
        days: number;
        labels: Record<string, PullbackSummary>;
        all: PullbackSummary;
      };
    };
  } | null;
}

/** Senaste swingfilen (data/swing/<datum>.json) med historiken, eller null. Valfri; en trasig fil visas inte. */
/** En post i vyn Rotationer (scripts/rotation.py). */
export interface RotationItem {
  key: string; name: string; group: string;
  /** "pe" (relativ styrka i procentenheter), "bp" (räntepunkter) eller "pct" (procent). */
  unit: "pe" | "bp" | "pct";
  benchmark?: string; companies?: number; day?: string; last?: number;
  rs5_pp?: number; rs20_pp?: number; volume5_ratio?: number | null; volume20_ratio?: number | null;
  chg5?: number; chg20?: number;
  /** Hur ovanlig 5-dagarsförändringen är mot det senaste årets 5-dagarsförändringar. */
  z5: number | null;
}
export interface RotationView {
  date: string; as_of: string; generated_at: string;
  thresholds: { horizons: number[]; volume_base_days: number; z_year: number; top_n: number };
  items: RotationItem[]; top: string[]; errors?: string[];
}

/** Senaste rotationsfilen (data/rotation/<datum>.json), eller null. */
export function loadLatestRotation(): RotationView | null {
  const dir = join(DATA, "rotation");
  if (IS_MOCK || !existsSync(dir)) return null;
  const files = readdirSync(dir).filter((f) => f.endsWith(".json") && DATE_RE.test(f.slice(0, -5))).sort();
  if (files.length === 0) return null;
  try {
    return readJson<RotationView>(join(dir, files[files.length - 1]));
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa rotationsfilen, visar sidan utan:`, err);
    return null;
  }
}

export function loadLatestSwing(): SwingView | null {
  if (!existsSync(SWING_DIR)) return null;
  const files = readdirSync(SWING_DIR)
    .filter((f) => f.endsWith(".json") && DATE_RE.test(f.slice(0, -5)))
    .sort();
  if (files.length === 0) return null;
  const path = join(SWING_DIR, files[files.length - 1]);
  try {
    const raw = readJson<{
      date: string;
      as_of: string | null;
      expected_day?: string;
      coverage?: { with_day: number; with_expected: number; of: number };
      short_as_of?: string | null;
      thresholds: SwingView["thresholds"];
      labels: Record<string, string>;
      ranking_criteria?: Record<string, string>;
      a_level_criteria?: Record<string, string>;
      bbrekyl_criteria?: Record<string, string>;
      vcp_criteria?: Record<string, string>;
      oversald_confirmations?: Record<string, string>;
      strategies?: SwingView["strategies"];
      companies: SwingRow[];
      missing?: SwingMissing[];
      delisted?: SwingDelisted[];
    }>(path);
    const historyPath = join(SWING_DIR, "history.json");
    const history = existsSync(historyPath) ? readJson<NonNullable<SwingView["history"]>>(historyPath) : null;
    // Bollingerkontrollen under dagen (09:20, 13:20) ersätter gårdagens läge för kandidaterna i samma swingfil.
    const check = IS_MOCK ? null : loadLatestBollinger();
    const pb = check?.pullback && check.pullback.swing_date === raw.date ? check.pullback : null;
    const bbs = check?.bbrekyl && check.bbrekyl.swing_date === raw.date ? check.bbrekyl : null;
    const vcs = check?.vcp && check.vcp.swing_date === raw.date ? check.vcp : null;
    const oss = check?.oversald && check.oversald.swing_date === raw.date ? check.oversald : null;
    // Kontrollens rad för en strategi: läget mot banden och status i dag ersätter gårdagens läge.
    const merge = <T extends { levels: unknown | null }>(part: T | undefined, r: BollingerCheckRow | undefined): T | undefined => {
      if (!part?.levels || !r || !check) return part;
      const { ticker: _t, name: _n, today, momentum: _m, ...pos } = r;
      return {
        ...part,
        bollinger: { ...pos, checked_at: check.checked_at },
        ...(today ? { today: { ...today, checked_at: check.checked_at } } : {}),
      };
    };
    const live = new Map((pb?.rows ?? []).map((r) => [r.ticker, r]));
    const liveBb = new Map((bbs?.rows ?? []).map((r) => [r.ticker, r]));
    const liveVcp = new Map((vcs?.rows ?? []).map((r) => [r.ticker, r]));
    const liveOs = new Map((oss?.rows ?? []).map((r) => [r.ticker, r]));
    // Nyhetskontrollen i Översåld med bekräftelse för den här swingfilen.
    const osNews = IS_MOCK ? new Map<string, OversaldNews>() : loadOversaldNews(raw.date);
    const rows = raw.companies.map((c) => {
      // RSI och Stoch RSI med dagens kurs (samma för båda strategierna).
      const mom = (live.get(c.ticker) ?? liveBb.get(c.ticker) ?? liveVcp.get(c.ticker) ?? liveOs.get(c.ticker))?.momentum;
      return {
        ...c,
        pullback: merge(c.pullback, live.get(c.ticker)),
        bbrekyl: merge(c.bbrekyl, liveBb.get(c.ticker)),
        vcp: merge(c.vcp, liveVcp.get(c.ticker)),
        ...(c.oversald ? { oversald: { ...merge(c.oversald, liveOs.get(c.ticker))!, news: osNews.get(c.ticker) ?? null } } : {}),
        ...(mom && check ? { momentum: { ...mom, checked_at: check.checked_at } } : {}),
      };
    });
    return {
      date: raw.date,
      asOf: raw.as_of,
      expectedDay: raw.expected_day ?? null,
      coverage: raw.coverage ?? null,
      shortAsOf: raw.short_as_of ?? null,
      thresholds: raw.thresholds,
      rankingCriteria: raw.ranking_criteria ?? {},
      aLevelCriteria: raw.a_level_criteria ?? {},
      bbrekylCriteria: raw.bbrekyl_criteria ?? {},
      vcpCriteria: raw.vcp_criteria ?? {},
      oversaldConfirmations: raw.oversald_confirmations ?? {},
      labels: raw.labels,
      strategies: raw.strategies ?? {},
      rows,
      missing: raw.missing ?? [],
      delisted: raw.delisted ?? [],
      events: IS_MOCK ? null : loadEvents(raw.date),
      intradayEvents: check?.intraday_events && check.intraday_events.date === raw.date
        ? withSectorNames(check.intraday_events)
        : null,
      insider: IS_MOCK ? null : loadInsider(),
      bollingerCheck: (pb || bbs || vcs || oss) && check
        ? {
          checked_at: check.checked_at, delay_note: check.delay_note,
          candidates: (pb?.candidates ?? 0) + (bbs?.candidates ?? 0) + (vcs?.candidates ?? 0) + (oss?.candidates ?? 0),
          rows: (pb?.rows.length ?? 0) + (bbs?.rows.length ?? 0) + (vcs?.rows.length ?? 0) + (oss?.rows.length ?? 0),
        }
        : null,
      history,
    };
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan Swing:`, err);
    return null;
  }
}

/** Ett fall i Insynsförsäljning utan dålig nyhet (scripts/insider_sell.py). */
export interface InsiderCase {
  id: string; ticker: string; name: string; sector: string | null; published: string; published_date: string;
  value_sek: number;
  persons: { person: string; position: string; closely_associated: string; value_sek: number; volume: number; published: string; transaction_dates: string[] }[];
  ref_day: string; day: string; move_pct: number; vs_index_pp: number; found_on: string;
  news_window: [string, string]; window_complete: boolean;
  news: { published: string; title: string; url: string; source: string }[];
  judgement: {
    class: "ingen negativ nyhet" | "negativ nyhet"; reason: string; label: string; window_complete: boolean;
    news_urls: string[]; judged_at: string;
  } | null;
}
export interface InsiderView {
  generated_at: string;
  thresholds: { min_sek: number; move_pp: number; news_before_days: number; news_after_days: number; bid_weeks: number };
  under_offer: string[];
  cases: InsiderCase[];
}

/** Nyhetskontrollen i Översåld med bekräftelse (data/oversald/news.json) för en swingfil, per ticker. */
export function loadOversaldNews(swingDate: string): Map<string, OversaldNews> {
  const path = join(DATA, "oversald", "news.json");
  if (!existsSync(path)) return new Map();
  try {
    const data = readJson<{ cases: (OversaldNews & { ticker: string; swing_date: string })[] }>(path);
    return new Map(data.cases.filter((c) => c.swing_date === swingDate).map((c) => [c.ticker, c]));
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar Översåld utan nyhetskontroll:`, err);
    return new Map();
  }
}

/** Insynsförsäljning utan dålig nyhet (data/insider/cases.json), eller null. En trasig fil visas inte. */
export function loadInsider(): InsiderView | null {
  const path = join(DATA, "insider", "cases.json");
  if (!existsSync(path)) return null;
  try {
    return readJson<InsiderView>(path);
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar Swing utan insynsförsäljning:`, err);
    return null;
  }
}

/** Sektorerna står som id i händelsefilerna; sidan visar namnen (sectors.json). */
function withSectorNames<T extends { events: SwingEvent[] }>(data: T): T {
  const names = new Map(loadSectors().map((x) => [x.id, x.name]));
  const name = (id: string | null) => (id ? names.get(id) ?? id : null);
  for (const e of data.events) {
    e.sector = name(e.sector);
    for (const p of e.peers) p.sector = name(p.sector);
  }
  return data;
}

/** Händelser i sektorn för ett datum (data/events/<datum>.json), eller null. En trasig fil visas inte. */
export function loadEvents(date: string): EventsView | null {
  const path = join(DATA, "events", `${date}.json`);
  if (!existsSync(path)) return null;
  try {
    return withSectorNames(readJson<EventsView>(path));
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar Swing utan händelser:`, err);
    return null;
  }
}

/** Datum med morgonrapport, nyast först. */
export function listMorningDates(): string[] {
  if (!existsSync(MORNING_DIR)) return [];
  return readdirSync(MORNING_DIR)
    .filter((f) => f.endsWith(".json"))
    .map((f) => f.slice(0, -5))
    .filter((d) => DATE_RE.test(d))
    .sort()
    .reverse();
}

export function loadMorning(day: string): MorningReport {
  return readJson<MorningReport>(join(MORNING_DIR, `${day}.json`));
}

// Eftermiddagsuppdateringen (scripts/afternoon.py, schema/afternoon.schema.json).
const AFTERNOON_DIR = IS_MOCK ? join(DATA, "mock", "afternoon") : join(DATA, "afternoon");
export interface AfternoonReaction {
  ticker: string;
  name: string;
  scope: string;
  published: string;
  title: string;
  url: string;
  after_close: boolean;
  close: number | null;
  change_pct: number | null;
  relative_pp: number | null;
  /** Analytikerlänkar ur instruments.csv (Placeras taggsida, Affärsvärldens bolagssida); saknas i äldre filer. */
  links?: { placera: string | null; affarsvarlden: string | null };
}
export interface AfternoonReport {
  date: string;
  generated_at: string;
  scopes: string[];
  price_day: string | null;
  index: { ticker: string; name: string; change_pct: number | null };
  companies: AfternoonReaction[];
  errors: string[];
}

function afternoonDays(): string[] {
  if (!existsSync(AFTERNOON_DIR)) return [];
  return readdirSync(AFTERNOON_DIR)
    .filter((f) => f.endsWith(".json") && DATE_RE.test(f.slice(0, -5)))
    .map((f) => f.slice(0, -5))
    .sort();
}

/** Senaste eftermiddagsuppdateringen, eller null. Valfri fil; en trasig fil visas inte. */
export function loadLatestAfternoon(): AfternoonReport | null {
  const days = afternoonDays();
  return days.length > 0 ? loadAfternoon(days[days.length - 1]) : null;
}

/** Senaste eftermiddagsuppdateringen före ett datum, högst fyra dagar bakåt (förra handelsdagen
 * även över en helg och en helgdag) – morgonrapportens kursreaktion – eller null. */
export function loadAfternoonBefore(day: string): AfternoonReport | null {
  const earliest = new Date(`${day}T12:00:00Z`);
  earliest.setUTCDate(earliest.getUTCDate() - 4);
  const from = earliest.toISOString().slice(0, 10);
  const days = afternoonDays().filter((d) => d < day && d >= from);
  return days.length > 0 ? loadAfternoon(days[days.length - 1]) : null;
}

/**
 * Rapportutfallen för kursreaktionens bolag, per ticker: ur körningen bolaget listades i
 * (morgon eller uppdatering), annars ur veckans fil (måndagens uppsamling).
 */
export function loadReactionOutcomes(report: AfternoonReport): Map<string, ReportResult> {
  const out = new Map<string, ReportResult>();
  const scopes = [...new Set(report.companies.map((c) => c.scope))];
  const weeks = [...new Set(report.companies.map((c) => {
    const [y, m, d] = c.scope.slice(0, 10).split("-").map(Number);
    return isoWeek(y, m, d);
  }))];
  for (const scope of [...scopes, ...weeks]) {
    for (const r of loadResults(scope)?.reports ?? []) if (!out.has(r.ticker)) out.set(r.ticker, r);
  }
  return out;
}

function loadAfternoon(day: string): AfternoonReport | null {
  const path = join(AFTERNOON_DIR, `${day}.json`);
  if (!existsSync(path)) return null;
  try {
    return readJson<AfternoonReport>(path);
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan eftermiddagsuppdatering:`, err);
    return null;
  }
}

/** Rapportutfallen från en dags uppdateringar (data/results/updates/<datum>T<hhmm>.json), sammanslagna. */
export function loadUpdateResults(day: string): ResultsView | null {
  const dir = join(RESULTS_DIR, "updates");
  if (!existsSync(dir)) return null;
  const files = readdirSync(dir)
    .filter((f) => f.startsWith(`${day}T`) && f.endsWith(".json"))
    .sort();
  const all = files.map((f) => loadResults(f.slice(0, -5))).filter((r) => r !== null);
  if (all.length === 0) return null;
  return {
    reports: all.flatMap((r) => r.reports).sort((a, b) => a.published.localeCompare(b.published)),
    missingBatches: all.flatMap((r) => r.missingBatches),
    // En underkänd rapport som en senare uppdatering samma dag fått fram visas inte som underkänd.
    rejected: all
      .flatMap((r) => r.rejected)
      .filter((x) => !all.some((r) => r.reports.some((y) => y.ticker === x.ticker))),
  };
}
const WEEK_RE = /^\d{4}-W\d{2}$/;

export type Impact = "direkt" | "indirekt";
export type Direction = "positiv" | "negativ" | "blandad" | "oklar";

export interface Sector {
  id: string;
  name: string;
}

export interface Quote {
  change_pct: number;
  close: number;
  currency: string;
  /** Skillnad mot index i procentenheter; null/saknas om ingen jämförelse finns. */
  relative_pp?: number | null;
}

export interface IndexQuote {
  ticker: string;
  name: string;
  change_pct: number;
}

export interface ListedCompany {
  name: string;
  ticker: string;
  exchange: string;
  impact: Impact;
  rationale: string;
  quote: Quote | null;
}

export interface NotInListCompany {
  name: string;
  impact: Impact;
  rationale: string;
}

export interface SectorImpact {
  sector: Sector;
  direction: Direction;
  rationale: string;
}

import type { Tone } from "./tone";
export type { Tone } from "./tone";
import type { CalendarEvent } from "./calendar";
import { shortUntil, type SignalRow } from "./signals";
import type { Consensus } from "./consensus";
import type { RejectedReport, ReportResult, ResultsView } from "./results";
import type { ValuationRow } from "./valuation";
import { isoWeek } from "./weekCheck";

export interface Sentiment {
  label: Tone;
  rationale: string;
}

export interface ItemView {
  id: string;
  sentiment: Sentiment | null;
  headline: string;
  summary: string;
  published: string;
  sourceName: string;
  sourceUrl: string;
  listed: ListedCompany[];
  notInList: NotInListCompany[];
  impacts: SectorImpact[];
}

export interface SectorView {
  sector: Sector;
  summary: string;
  items: ItemView[];
}

export interface PolicyRate {
  value: number;
  date: string;
  previousValue: number | null;
  changedOn: string | null;
  sourceUrl: string;
}

export interface WeekView {
  week: string;
  start: string;
  end: string;
  mock: boolean;
  hasPrices: boolean;
  /** Jämförelseindex för veckan (ur kursfilen), om det kunde hämtas. */
  index: IndexQuote | null;
  policyRate: PolicyRate | null;
  analysis: Analysis | null;
  /** Rapportkalendern för veckan efter, om den finns. */
  calendar: CalendarView | null;
  /** Signalöversikten per bolag, om den finns. */
  signals: SignalsView | null;
  /** Kurs mot vinst i år, om den finns. */
  valuation: ValuationView | null;
  /** Rapportutfall för bolag som rapporterat under veckan, om de finns. */
  results: ResultsView | null;
  sectors: SectorView[];
}

export interface SignalsView {
  generatedAt: string;
  thresholds: {
    volume_ratio: number;
    near_52w_pct: number;
    /** Bara i äldre filer (blankningssignalen, till 2026-11-11). */
    short_aggregate_pp?: number;
    big_move_pp: number;
    pe_up_pct: number;
    /** Blankningssignalen bara vid ändrad sammanlagd blankning (saknas i äldre filer). */
    short_only_aggregate?: boolean;
  };
  rows: SignalRow[];
  /** Blankningsunderlaget gäller bara t.o.m. denna dag (före veckans slut), annars null. */
  shortUntil: string | null;
}

/** Signalfilen är valfri – saknas den, eller är den trasig, visas ingen flik för den. */
export function loadSignals(week: string): SignalsView | null {
  const path = join(SIGNALS_DIR, `${week}.json`);
  if (!existsSync(path)) return null;
  try {
    const raw = readJson<{
      generated_at: string; thresholds: SignalsView["thresholds"]; companies: SignalRow[];
      period: { end: string }; short_as_of?: string | null;
    }>(path);
    return {
      generatedAt: raw.generated_at, thresholds: raw.thresholds, rows: raw.companies,
      shortUntil: shortUntil(raw.short_as_of ?? null, raw.period.end),
    };
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan signaler:`, err);
    return null;
  }
}

export interface CalendarView {
  week: string;
  generatedAt: string;
  /** Datum för konsensusfilen som visas, om någon finns. */
  consensusDate: string | null;
  events: (CalendarEvent & { consensus: Consensus | null })[];
}

/** Veckan efter en veckas söndag ("2026-10-18" -> "2026-W43"). */
export function weekAfter(sunday: string): string {
  const d = new Date(`${sunday}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return isoWeek(d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate());
}

const CONSENSUS_DIR = IS_MOCK ? join(DATA, "mock", "consensus") : join(DATA, "consensus");
const RESULTS_DIR = IS_MOCK ? join(DATA, "mock", "results") : join(DATA, "results");
const VALUATION_DIR = IS_MOCK ? join(DATA, "mock", "valuation") : join(DATA, "valuation");

export interface ValuationView {
  asOf: string;
  yearStart: string;
  indexYtd: number | null;
  thresholds: { verdict_pct: number; pe_max: number; big_move_pct: number; eps_change_max_pct: number };
  rows: ValuationRow[];
}

/** Kurs mot vinst (scripts/valuation.py) – valfri fil; saknas den visas ingen flik. */
export function loadValuation(week: string): ValuationView | null {
  const path = join(VALUATION_DIR, `${week}.json`);
  if (!existsSync(path)) return null;
  try {
    const raw = readJson<{ as_of: string; year_start: string; index: { ytd_pct: number | null };
      thresholds: ValuationView["thresholds"]; companies: ValuationRow[] }>(path);
    return { asOf: raw.as_of, yearStart: raw.year_start, indexYtd: raw.index.ytd_pct, thresholds: raw.thresholds,
      rows: raw.companies };
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan Kurs mot vinst:`, err);
    return null;
  }
}

/** Rapportutfall (scripts/results.py) för en vecka, en morgonkörning (datum,
 * data/results/morning/<datum>.json) eller en uppdatering (datumThhmm, data/results/updates/).
 * Valfri fil; saknas den visas ingenting. */
export function loadResults(scope: string): ResultsView | null {
  const path = DATE_RE.test(scope)
    ? join(RESULTS_DIR, "morning", `${scope}.json`)
    : UPDATE_RE.test(scope)
      ? join(RESULTS_DIR, "updates", `${scope}.json`)
      : join(RESULTS_DIR, `${scope}.json`);
  if (!existsSync(path)) return null;
  try {
    const raw = readJson<{ reports: ReportResult[]; missing_batches: number[]; rejected?: RejectedReport[] }>(path);
    return { reports: raw.reports, missingBatches: raw.missing_batches, rejected: raw.rejected ?? [] };
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan rapportutfall:`, err);
    return null;
  }
}

/** Senaste konsensusfilen (scripts/consensus.py): datum och konsensus per ticker, eller null. */
export function loadLatestConsensus(): { date: string; byTicker: Map<string, Consensus> } | null {
  if (!existsSync(CONSENSUS_DIR)) return null;
  const files = readdirSync(CONSENSUS_DIR).filter((f) => DATE_RE.test(f.slice(0, -5)) && f.endsWith(".json")).sort();
  if (files.length === 0) return null;
  try {
    const raw = readJson<{ date: string; companies: Consensus[] }>(join(CONSENSUS_DIR, files[files.length - 1]));
    return { date: raw.date, byTicker: new Map(raw.companies.map((c) => [c.ticker, c])) };
  } catch (err) {
    console.warn("[veckans-finans] kunde inte läsa konsensusfilen, visar kalendern utan konsensus:", err);
    return null;
  }
}

/** Kalenderfilen är valfri – saknas den, eller är den trasig, visas ingen flik för den. */
export function loadCalendar(week: string): CalendarView | null {
  const path = join(CALENDAR_DIR, `${week}.json`);
  if (!existsSync(path)) return null;
  try {
    const raw = readJson<{ week: string; generated_at: string; events: CalendarEvent[] }>(path);
    const consensus = loadLatestConsensus();
    return {
      week: raw.week,
      generatedAt: raw.generated_at,
      consensusDate: consensus?.date ?? null,
      events: raw.events.map((e) => ({
        ...e,
        consensus: e.kind === "rapport" ? (consensus?.byTicker.get(e.ticker) ?? null) : null,
      })),
    };
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan kalender:`, err);
    return null;
  }
}

/** Handelsbanken-sammanfattningarna i rådatarepot (data/raw/hb/<id>.json, scripts/hb_manual.py); tom lista i mockläget
 *  eller utan mapp. En trasig fil hoppas över. */
export function loadHbSummaries(): HbSummary[] {
  const dir = join(DATA, "raw", "hb");
  if (IS_MOCK || !existsSync(dir)) return [];
  const out: HbSummary[] = [];
  for (const f of readdirSync(dir).filter((f) => /^[0-9a-f]{16}\.json$/.test(f))) {
    try {
      out.push(readJson<HbSummary>(join(dir, f)));
    } catch (err) {
      console.warn(`[veckans-finans] kunde inte läsa ${f}, hoppar över:`, err);
    }
  }
  return out;
}

/** Uppföljningen av ett fall (scripts/swing_eval.py follow_up). */
export interface SwingEvalFollow {
  day: string; move_pct: number; vs_index_pp: number; max_high_r: number | null; volume_ratio: number | null;
}
/** Andel med 95 % konfidensintervall (Wilson). */
export interface SwingEvalShare { k: number; n: number; share: number | null; ci: [number, number] | null }
export interface SwingEvalPattern {
  feature: string; text: string; cases: number; top: SwingEvalShare; other: SwingEvalShare; diff_pp: number | null;
  weeks_held: number; held: boolean;
}
/** Den dagliga utvärderingen i fliken Swing (data/raw/swing_eval/summary.json, scripts/swing_eval.py). */
/** Ett fall i utvärderingen (de fält sidan visar). */
export interface SwingEvalCase {
  ticker: string; name: string; sector: string | null; strategies: string[]; strong: boolean; signals: string[];
  labels: string[]; criteria: Record<string, string[]>; volume_ratio: number | null; rsi14: number | null;
  stoch_k: number | null; stoch_d?: number | null; r: number | null; support_r: number | null;
  resistance_r: number | null; report_5d: boolean; features: string[]; regime: string | null;
}
/** Marknadsläget vid en stängning (scripts/swing_eval.market_state). */
export interface SwingEvalMarket {
  day: string;
  index: { close: number; ma50: number; ma200: number; vs_ma50_pct: number; vs_ma200_pct: number; vol20: number;
    change20_pct: number };
  trend: string; volatility: string; regime: string; regime_text: string; prev_regime: string;
  breadth: { above_ma50_pct: number | null; week_ago_pct: number | null; change_pp: number | null; companies: number };
  new_highs: number; new_lows: number;
  sectors: { sector: string; name: string; companies: number; rs20_pp: number; volume_ratio: number | null;
    rs5_pp?: number; rs5_prev_pp?: number }[];
  /** Sektor i rörelse (saknas i äldre marknadslägen). */
  sector_moves?: SwingEvalSectorMove[];
  signs: { kind: string; text: string }[];
}
export interface SwingEvalSectorMove {
  sector: string; name: string; day_up: boolean; turned: boolean; rs5_pp: number; rs5_prev_pp: number;
  companies: { name: string; vs_index_pp: number }[];
}
export interface SwingEvalRate { cases: number; successes: number; share: number | null; ci: [number, number] | null }
/** Andel lyckade och dåliga uppgångar (scripts/swing_eval.py _rates). */
export interface SwingEvalRates extends SwingEvalRate { bad: number; bad_share: number | null; bad_ci: [number, number] | null }
export interface SwingEvalPatterns { horizon: number; cases: number; top_n: number; weeks: string[]; features: SwingEvalPattern[] }
/** Den dagliga utvärderingen i fliken Swing (data/raw/swing_eval/summary.json, scripts/swing_eval.py). */
export interface SwingEval {
  schema_version: number;
  generated_at: string;
  period: { start: string | null; end: string | null };
  snapshots: number; entries: number;
  /** Signaldagar med full femdagarsuppföljning och antal uppgångar (ett fall per uppgång) som mönstren bygger på. */
  full_days: string[]; episodes: number;
  thresholds: { top_share: number; top_n: number; hold_weeks: number; min_feature_cases: number; horizons: number[];
    success_pp: number; success_days: number; similar_days: number; similar_min: number;
    similar_jaccard: number; breadth_alert_pp: number; sector_volume_alert: number; vol_calm_max: number;
    sector_move_min: number; sector_move_pp: number; oversold_rsi2: number;
    /** Varningsmarkeringen "RSI(14) högst" (utesluter inget) och gränsen för pilarna i veckans utfall. */
    warn_rsi14?: number; arrow_pp?: number;
    volume_high: number; volume_low: number; rsi_high: number; rsi_low: number; stoch_high: number; stoch_low: number;
    support_r: number; resistance_r: number };
  feature_texts: Record<string, string>;
  regime_texts: Record<string, string>;
  market_today: SwingEvalMarket | null;
  market_week_ago: SwingEvalMarket | null;
  top: { day: string; followed_day: string; cases: number; regime: string | null;
    rows: (SwingEvalCase & { follow: SwingEvalFollow })[] } | null;
  /** Mönstren per fönster ("2v", "6v", "lage", "alla") och horisont ("3", "5"). */
  patterns: Record<string, { text: string; regime: string | null; days: string[] } & Record<string, SwingEvalPatterns>>;
  /** Lyckade fall, nyast först. */
  successes: (SwingEvalCase & { day: string; max_vs_index_pp: number | null; max_high_r: number | null;
    episode_days: string[]; success_day: string | null; follow: Record<string, SwingEvalFollow> })[];
  /** Sektorns andel lyckade och dåliga senaste 4 veckorna (saknas i äldre filer). */
  sector_recent?: { since: string; sectors: Record<string, SwingEvalRates> };
  /** Kandidaternas utfall vecka för vecka, med pil mot veckan före (saknas i äldre filer). */
  weekly_outcomes?: (SwingEvalRates & { week: string; days: number; share_arrow: string | null; bad_arrow: string | null })[];
  /** Översåld med bekräftelse: Föll med kollega mot övriga kandidater, efter 1, 3 och 5 dagar (saknas i äldre filer). */
  oversald_peer?: {
    period: { start: string | null; end: string | null }; horizons: number[];
    cases: Partial<Record<"peer_fall" | "others" | "peer_fall_confirmed" | "others_confirmed" | "rising_volume" | "no_rising_volume", number>>;
    groups: Partial<Record<"peer_fall" | "others" | "peer_fall_confirmed" | "others_confirmed" | "rising_volume" | "no_rising_volume", Record<string, EventOutcome>>>;
    note: string;
  };
  /** Stigande stängningar med ökande volym: med och utan, bland uppgångar där den prövats (saknas i äldre filer). */
  rising_volume?: { with: PullbackAEval; without: PullbackAEval };
  /** A-läget i Pullback i trend mot övriga Pullback-uppgångar (saknas i äldre filer). */
  pullback_a?: {
    a: PullbackAEval; others: PullbackAEval;
    /** Fall vars A-läge fyllts i efterhand (ögonblicksbilder från före A-läget). */
    filled: number;
  };
  success_recent: { since: string; all: SwingEvalRate; by_regime: Record<string, SwingEvalRate>;
    by_strategy: Record<string, SwingEvalRate> };
  /** Alla avgjorda fall: [signaldag, strategier, starka signaler, sektor, läge, "lyckad" | "ej"]. */
  cases_index: [string, string[], boolean, string | null, string | null, string][];
  alerts: { swing_date: string | null; day: string | null;
    similar: { ticker: string; name: string; strategies: string[]; matches: number; similar_cases: number;
      similar_successes: number; examples: string[]; similar_bad?: number; rsi14?: number | null; rsi_warn?: boolean;
      similar_share?: number; base_share?: number | null }[];
    market: { kind: string; text: string }[];
    sector_moves: SwingEvalSectorMove[];
    oversold: { companies: { ticker: string; name: string; sector: string | null; rsi2: number; vs_ma200_pct: number;
        rs_pct?: number | null }[];
      /** Antal träffar och listans storlek; broad = fler än 10 % (bara de fem med högst relativ styrka visas). */
      count?: number; of?: number | null; broad?: boolean;
      regime: string | null; regime_text: string | null; tried: Record<string, SwingEvalRate> } };
  note: string;
  /** Händelser i sektorn: kollegornas utfall efter 1, 3 och 5 dagar per Claudes klass (saknas i äldre filer). */
  events_outcomes?: {
    period: { start: string | null; end: string | null }; horizons: number[];
    events: Record<string, number>;
    by_class: Record<string, Record<"all" | "followed", Record<string, EventOutcome>>>;
    /** Kollegorna som följde med: nära eller över 52v-högsta eller rekordnivån mot övriga (saknas i äldre filer). */
    followed_by_top?: Record<"near_top" | "other", Record<string, EventOutcome>>;
    note: string;
  };
  /** Claudes senaste veckotext (data/raw/swing_eval/notes/<vecka>.json), märkt som tolkning. */
  weekly?: { week: string; label: string; text: string } | null;
}

/** Utvärderingen ur rådatarepot med den senaste veckotexten; null i mockläget eller utan underlag. */
export function loadSwingEval(): SwingEval | null {
  const dir = join(DATA, "raw", "swing_eval");
  const path = join(dir, "summary.json");
  if (IS_MOCK || !existsSync(path)) return null;
  try {
    const out = readJson<SwingEval>(path);
    if ((out.schema_version ?? 1) < 4) return null; // äldre format: byggs om vid nästa morgonkörning
    const notes = join(dir, "notes");
    const latest = existsSync(notes)
      ? readdirSync(notes).filter((f) => /^\d{4}-W\d{2}\.json$/.test(f)).sort().pop()
      : undefined;
    out.weekly = latest ? readJson<SwingEval["weekly"]>(join(notes, latest)) : null;
    return out;
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar Swing utan utvärdering:`, err);
    return null;
  }
}

function readJson<T>(path: string): T {
  return JSON.parse(readFileSync(path, "utf-8")) as T;
}

export function loadSectors(): Sector[] {
  return readJson<Sector[]>(join(DATA, "sectors.json"));
}

/** Tillgängliga veckor, nyast först. */
export function listWeeks(): string[] {
  if (!existsSync(WEEKS_DIR)) return [];
  return readdirSync(WEEKS_DIR)
    .filter((f) => f.endsWith(".json"))
    .map((f) => f.slice(0, -5))
    .filter((w) => WEEK_RE.test(w))
    .sort()
    .reverse();
}

// Blanknings- och insynsanalys (scripts/registers.py, schema/analysis.schema.json).
export interface ShortChange {
  ticker: string;
  name: string;
  start_pct: number;
  end_pct: number;
  change_pp: number;
  /** Senaste positionsdatum under veckan (positioner ≥ 0,5 %; saknas i äldre filer). */
  last_change_date?: string;
  holders?: { holder: string; start_pct: number; end_pct: number; change_pp: number; date?: string }[];
}
export interface ShortBlock {
  available: boolean;
  note: string | null;
  start_as_of: string | null;
  end_as_of: string | null;
  changes: ShortChange[];
}
export interface InsiderTransaction {
  person: string;
  position: string;
  closely_associated: string;
  side: "köp" | "försäljning";
  transaction_date: string;
  published_date: string;
  volume: number;
  price: number;
  value_sek: number;
  /** Utanför handelsplats enligt FI – ingår i summorna men markeras (saknas i äldre filer). */
  off_exchange?: boolean;
  /** Arbetsdagar från affär till publicering, och om det var fler än tre (saknas i äldre filer). */
  business_days_to_publication?: number;
  late_report?: boolean;
}
export interface InsiderCompany {
  ticker: string;
  name: string;
  buy_value_sek: number;
  sell_value_sek: number;
  net_value_sek: number;
  buyers: string[];
  sellers: string[];
  cluster_buy: boolean;
  cluster_sell: boolean;
  /** Målbolag för uppköpsbud/avnotering enligt veckans nyheter (saknas i äldre filer). */
  under_offer?: boolean;
  transactions: InsiderTransaction[];
}
export interface Analysis {
  week: string;
  top_n: number;
  /** Bara i äldre analysfiler (blankning räknas inte sedan 2026-11-11); sidan visar dem som de var. */
  short_positions?: ShortBlock;
  short_aggregate?: ShortBlock;
  insider: {
    threshold_sek: number;
    cluster_min_persons: number;
    days_covered: string[];
    days_missing: string[];
    companies: InsiderCompany[];
  };
}

/** Analysfilen är valfri – saknas den, eller är den trasig, visas ingen flik för den. */
export function loadAnalysis(week: string): Analysis | null {
  const path = join(ANALYSIS_DIR, `${week}.json`);
  if (!existsSync(path)) return null;
  try {
    return readJson<Analysis>(path);
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan insyn:`, err);
    return null;
  }
}

/** Kursfilen är valfri – saknas den, eller är den trasig, visas sidan utan kurser. */
function loadPrices(week: string): { quotes: Record<string, Quote>; index: IndexQuote | null } | null {
  const path = join(PRICES_DIR, `${week}.json`);
  if (!existsSync(path)) return null;
  try {
    const data = readJson<{ quotes: Record<string, Quote>; index?: IndexQuote }>(path);
    return data.quotes ? { quotes: data.quotes, index: data.index ?? null } : null;
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan kurser:`, err);
    return null;
  }
}

// Rå struktur enligt schema/week.schema.json – bara de fält sidan använder.
interface RawCompany {
  name: string;
  match: "matchad" | "ej i listan";
  ticker: string | null;
  yahoo_ticker: string | null;
  exchange: string | null;
  impact: Impact;
  rationale: string;
}
interface RawItem {
  id: string;
  headline: string;
  summary: string;
  published: string;
  source: { name: string; url: string };
  companies: RawCompany[];
  sector_impacts: { sector: string; direction: Direction; rationale: string }[];
  sentiment?: { label: Tone; rationale: string; basis: number[] };
}
interface RawWeek {
  week: string;
  period: { start: string; end: string };
  mock?: boolean;
  key_figures?: {
    policy_rate?: {
      value: number;
      date: string;
      previous_value: number | null;
      changed_on: string | null;
      source_url: string;
    };
  };
  sectors: { id: string; summary: string; items: RawItem[] }[];
}

export function loadWeek(week: string): WeekView {
  const raw = readJson<RawWeek>(join(WEEKS_DIR, `${week}.json`));
  if (!IS_MOCK && raw.mock) {
    // Extra spärr utöver validate.py: exempeldata får aldrig publiceras.
    throw new Error(`${week}.json är markerad som mock men ligger i data/weeks/`);
  }

  const sectors = loadSectors();
  const byId = new Map(sectors.map((s) => [s.id, s]));
  const sectorOf = (id: string): Sector => byId.get(id) ?? { id, name: id };
  const prices = loadPrices(week);
  const quotes = prices?.quotes ?? null;

  const toItem = (it: RawItem): ItemView => ({
    id: it.id,
    // basis (citatindex) används bara av valideringen; evidence läses aldrig in i sidan.
    sentiment: it.sentiment ? { label: it.sentiment.label, rationale: it.sentiment.rationale } : null,
    headline: it.headline,
    summary: it.summary,
    published: it.published,
    sourceName: it.source.name,
    sourceUrl: it.source.url,
    listed: it.companies
      .filter((c) => c.match === "matchad" && c.ticker)
      .map((c) => ({
        name: c.name,
        ticker: c.ticker!,
        exchange: c.exchange ?? "",
        impact: c.impact,
        rationale: c.rationale,
        quote: (c.yahoo_ticker && quotes?.[c.yahoo_ticker]) || null,
      })),
    notInList: it.companies
      .filter((c) => c.match === "ej i listan")
      .map((c) => ({ name: c.name, impact: c.impact, rationale: c.rationale })),
    impacts: it.sector_impacts.map((s) => ({
      sector: sectorOf(s.sector),
      direction: s.direction,
      rationale: s.rationale,
    })),
  });

  // Flikordningen följer sectors.json, inte filens ordning.
  const order = new Map(sectors.map((s, i) => [s.id, i]));
  const sectorViews = raw.sectors
    .map((s) => ({ sector: sectorOf(s.id), summary: s.summary, items: s.items.map(toItem) }))
    .sort((a, b) => (order.get(a.sector.id) ?? 99) - (order.get(b.sector.id) ?? 99));

  const pr = raw.key_figures?.policy_rate;
  return {
    week: raw.week,
    start: raw.period.start,
    end: raw.period.end,
    mock: Boolean(raw.mock),
    hasPrices: quotes !== null,
    index: prices?.index ?? null,
    policyRate: pr
      ? {
          value: pr.value,
          date: pr.date,
          previousValue: pr.previous_value,
          changedOn: pr.changed_on,
          sourceUrl: pr.source_url,
        }
      : null,
    analysis: loadAnalysis(week),
    calendar: loadCalendar(weekAfter(raw.period.end)),
    signals: loadSignals(week),
    results: loadResults(week),
    valuation: loadValuation(week),
    sectors: sectorViews,
  };
}

export function weekLabel(week: string): string {
  const [year, w] = week.split("-W");
  return `Vecka ${Number(w)}, ${year}`;
}

export function formatDate(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString("sv-SE", { day: "numeric", month: "long" });
}

const BOLLINGER_DIR = IS_MOCK ? join(DATA, "mock", "bollinger") : join(DATA, "bollinger");

export interface BollingerRow {
  ticker: string;
  name: string;
  price: number;
  upper: number;
  /** Kursen mot övre bandet i procent (≥ 0 vid eller över, negativ inom 1 % under). */
  vs_upper_pct: number;
}
export interface BollingerCheck {
  date: string;
  checked_at: string;
  delay_note: string;
  thresholds: { period: number; width: number; near_pct: number };
  checked: number;
  missing: number;
  over: BollingerRow[];
  near: BollingerRow[];
  /** Pullback-kandidaterna i dagens swingfil, med kursen mot båda banden (saknas i äldre filer, null utan swingfil). */
  pullback?: BollingerStrategySection | null;
  /** Samma avsnitt för Rekyl efter Bollingerutbrott (saknas i äldre filer, null utan swingfil). */
  bbrekyl?: BollingerStrategySection | null;
  /** Samma avsnitt för Momentum-utbrott (VCP) (saknas i äldre filer). */
  vcp?: BollingerStrategySection | null;
  /** Samma avsnitt för Översåld med bekräftelse (saknas i äldre filer). */
  oversald?: BollingerStrategySection | null;
  /** Negativa händelser i sektorn under dagen (scripts/events.py intraday); saknas i äldre filer, null vid fel. */
  intraday_events?: IntradayEvents | null;
}
/** Negativa händelser under dagen: samma regler som kvällens händelser, med dagens (fördröjda) kurs. */
export interface IntradayEvents {
  date: string; checked_at: string; thresholds: EventsView["thresholds"];
  /** Senaste hämtningen per källa (MFN, Cision); pressmeddelanden publicerade senare har inte kommit med. */
  news_until: Record<string, string | null>;
  events: SwingEvent[]; notice: string; error?: string;
}

/** En kandidats rad i Bollingerkontrollen: läget mot banden och status i dag. */
export type BollingerCheckRow = PullbackBollinger & {
  ticker: string; name: string; today?: Omit<PullbackToday, "checked_at"> | null; momentum?: Omit<SwingMomentum, "checked_at"> | null;
};
/** En strategis avsnitt i Bollingerkontrollen (scripts/bollinger.py strategy_section). */
export interface BollingerStrategySection {
  swing_date: string;
  candidates: number;
  rows: BollingerCheckRow[];
  /** Föregående kontroll samma dag, ändringarna sedan dess och notisens text (saknas i äldre filer). */
  status_since?: string | null;
  changes?: { ticker: string; name: string; from: string | null; to: string }[];
  notice?: string;
}
/** Senaste Bollingerkontrollen (data/bollinger/<datum>-<hhmm>.json, scripts/bollinger.py), eller null. */
export function loadLatestBollinger(): BollingerCheck | null {
  if (!existsSync(BOLLINGER_DIR)) return null;
  const files = readdirSync(BOLLINGER_DIR).filter((f) => /^\d{4}-\d{2}-\d{2}-\d{4}\.json$/.test(f)).sort();
  if (files.length === 0) return null;
  const path = join(BOLLINGER_DIR, files[files.length - 1]);
  try {
    return readJson<BollingerCheck>(path);
  } catch (err) {
    console.warn(`[veckans-finans] kunde inte läsa ${path}, visar sidan utan Bollingerkontroll:`, err);
    return null;
  }
}
