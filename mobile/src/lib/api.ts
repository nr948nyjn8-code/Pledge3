import Constants from 'expo-constants';
import { Platform } from 'react-native';
import { currentComp } from './competition';

// EXPO_PUBLIC_API_URL wins. Otherwise use the machine running the Expo dev server
// on port 8000, so the app works on a phone on the same Wi-Fi without config.
function baseUrl(): string {
  const env = process.env.EXPO_PUBLIC_API_URL;
  if (env) return env.replace(/\/$/, '');
  // Web build served by the server itself (hosted online): same site, no port.
  if (Platform.OS === 'web' && typeof window !== 'undefined' && !Constants.expoConfig?.hostUri) {
    return window.location.origin;
  }
  const host = Constants.expoConfig?.hostUri?.split(':')[0];
  if (host) return `http://${host}:8000`;
  if (Platform.OS === 'android') return 'http://10.0.2.2:8000';
  return 'http://localhost:8000';
}

export const API_URL = baseUrl();

/** Add ?comp=UCL when the app is on the Champions League (Premier League requests are unchanged). */
function c(path: string): string {
  if (currentComp() === 'PL') return path;
  return `${path}${path.includes('?') ? '&' : '?'}comp=${currentComp()}`;
}

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, {
    ...init,
    // only requests with a body need a content type (on GETs it forces an extra CORS "preflight" round trip)
    headers: init?.body ? { 'Content-Type': 'application/json', ...(init?.headers || {}) } : init?.headers,
  });
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      msg = (await r.json()).detail ?? msg;
    } catch {}
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

// Shared memory of recent GET answers. Screens that ask for the same thing (Home and Games both load the
// fixtures; the match page and its Bets tab) share one request, and coming back within a minute reuses the
// answer instead of asking the server again. Live scores are never kept (they have their own timer), and
// pull-to-refresh / Retry clears it (see useApi). The server caches its numbers for 30 minutes anyway.
const TTL_MS = 60_000;
const memo = new Map<string, { t: number; p: Promise<unknown> }>();

export function clearApiCache() {
  memo.clear();
}

function req<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? 'GET').toUpperCase();
  if (method !== 'GET') {
    // anything that changes server state (refresh odds, rebuild data) makes kept answers stale
    if (path.includes('/refresh')) memo.clear();
    return send<T>(path, init);
  }
  if (path.startsWith('/api/live')) return send<T>(path, init);
  const hit = memo.get(path);
  if (hit && Date.now() - hit.t < TTL_MS) return hit.p as Promise<T>;
  const p = send<T>(path, init);
  memo.set(path, { t: Date.now(), p });
  p.catch(() => memo.delete(path)); // never keep a failure
  return p;
}

export type TeamMeta = { name: string; short: string; colour: string; style?: string; tier?: string };
export type FixtureMeta = { id: string; date: string; time: string; round: string; home: TeamMeta; away: TeamMeta };

export type Fixture = FixtureMeta & {
  probs: { home: number; draw: number; away: number };
  xg: { home: number; away: number };
  best_odds: { home?: number; draw?: number; away?: number };
  odds_source: 'live' | 'demo' | 'none';
  summary: string;
};

export type Selection = {
  fixture_id: string; market: string; selection: string; market_name: string; label: string;
  model_prob: number; fair_odds: number | null;
  best?: { book: string; title: string; price: number } | null;
  prices: Record<string, number>;
  implied_prob?: number; edge_pct?: number; value?: boolean;
  last5: { home: boolean[]; away: boolean[] }; hit_rate: number | null; hit_n: number;
  avg: { value: number | string; label: string }; why: string;
  rules?: RuleTag[];
  stats_prob?: number; news_shift?: number;
  confidence?: Confidence;
};
export type Confidence = { for: number; against: number; level: 'strong' | 'mixed' | 'weak'; factors: { label: string; tone: 'for' | 'against' }[] };
export type Weather = { temp: number | null; wind: number; gusts: number; rain_mm: number; sky: string; goals_mult: number; notes: string[] };
export type Referee = { name: string; known: boolean; n?: number; cards?: number; fouls?: number; goals?: number; style?: string; league?: { cards: number; fouls: number; goals: number } };
export type MarketMove = { market: string; selection: string; from_pct: number; to_pct: number; move_pts: number; since: string; from_odds: number; to_odds: number };
export type MatchContext = {
  weather: Weather | null; referee: Referee | null;
  market?: { tracked: boolean; moves: MarketMove[]; outliers: { market: string; selection: string; book: string; price: number; others_odds: number }[] };
};
export type Suggestion = {
  key: string; fixture_id: string; date: string; time: string; home: string; away: string; market: string; selection: string;
  label: string; market_name: string; model_prob: number; stats_prob?: number | null; odds: number | null; fair_odds: number | null;
  why: 'rule' | 'confidence'; rules: string[]; confidence: Confidence; news: string[];
};
export type RuleTier = 'banker' | 'rule' | 'star' | 'weigh' | 'watch' | 'warn';
export type RuleTag = { id: string; tier: RuleTier; label: string; title: string; against: boolean; news_against?: boolean };
export type NewsNote = { tone: 'supports' | 'against' | 'info'; text: string };
export type Absence = {
  player: string; pos: string; status: string; chance: number | null; out_prob: number; news: string;
  since_days: number | null; role: string; goals: number; assists: number; attack_share: number; starts_share: number;
  impact: { own_goals_pct: number; opp_goals_pct: number }; weight_note: string | null;
};
export type Headline = { title: string; link: string; source: string; date: string | null; age_days: number | null; tags: string[] };
export type NewsFlag = { side: 'home' | 'away'; kind: string; level: 'small' | 'medium' | 'big'; text: string };
export type AiNews = {
  headline: string; confidence_note: string; read_at: string; model: string;
  factors: { side: 'home' | 'away' | 'both'; kind: string; text: string; effect: string; size: 'small' | 'medium' | 'big'; source: string; date: string }[];
  rule_checks: { rule: string; tone: 'supports' | 'against' | 'info'; text: string }[];
  sources: { url: string; title: string }[];
};
export type Fatigue = {
  level: 'none' | 'unknown' | 'heavy' | 'rotated' | 'normal' | 'rested_enough';
  att_mult: number; def_mult: number;
  last: { date: string; comp: string; opp: string | null; venue: 'H' | 'A' | null; days: number; score: { home: number | null; away: number | null } | null; lineups: boolean } | null;
  next: { date: string; comp: string; opp: string | null; days: number } | null;
  heavy: { player: string; pos: string; minutes: number }[];
  rested: { player: string; pos: string; minutes: number }[];
  rotation_risk: string[];
  recent?: { date: string; comp: string; opp: string | null; venue: 'H' | 'A' | null; days: number; score: { home: number | null; away: number | null } | null };
  upcoming?: { date: string; comp: string; opp: string | null; venue: 'H' | 'A' | null; days: number };
};
export type MatchNews = {
  enabled: boolean;
  fatigue?: Record<'home' | 'away', Fatigue>;
  context?: MatchContext;
  flags: NewsFlag[];
  availability: Record<'home' | 'away', { absences: Absence[]; att_mult: number; def_mult: number; known: boolean }>;
  headlines: Record<'home' | 'away', Headline[] | null>;
  adjust: { home: number; away: number; applied: boolean; in_window: boolean; note: string | null; xg_stats: { home: number; away: number }; xg: { home: number; away: number } };
  moved: { market: string; selection: string; label: string; market_name: string; stats: number; with_news: number }[];
  sources: { fpl: boolean; fpl_updated: string | null; fpl_error: string | null; headlines: boolean; headlines_error: string | null };
  ai: AiNews | null; ai_available: boolean;
};
export type HitRec = { hits: number; n: number; rate: number | null };
export type RuleLeg = {
  market: string; selection: string; label: string; market_name: string; model_prob: number;
  best?: { book: string; title: string; price: number } | null; backtest?: HitRec | null; baseline?: number | null;
};
export type RuleFired = {
  id: string; tier: RuleTier; title: string; text: string; label: string; desc: string;
  your_record: string | null; fired_before?: number | null; picks: RuleLeg[]; avoid: RuleLeg[];
  news?: NewsNote[]; source?: 'stats' | 'news';
};
export type Rec = {
  p: number; w: number; d: number; l: number; gf: number; ga: number; pts: number; ppg: number | null;
  gfpg: number | null; gapg: number | null; avg_total: number | null; btts: number | null; over25: number | null;
  under45: number | null; results: string;
};
export type ParGame = { date: string; venue: 'H' | 'A'; opp: string; opp_short?: string; gf: number; ga: number; pts: number; exp_pts: number; opp_pos: number | null };
export type ParForm = {
  games: ParGame[];
  total: { pts: number; exp_pts: number; gf: number; exp_gf: number; ga: number; exp_ga: number; n: number; pts_diff: number; gf_diff: number; ga_diff: number; avg_opp_pos: number | null };
};
export type Rest = { days: number | null; last_comp: string | null; last_date?: string; games_8d: number; next_extra: { date: string; comp: string; days: number } | null };
export type Checks = {
  similar: { home: Rec & { band: string; teams: string[] }; away: Rec & { band: string; teams: string[] } };
  form: { home: ParForm; away: ParForm };
  venue: { home: Rec; away: Rec };
  table: { home: number | null; away: number | null; played: { home: number; away: number } };
  schedule: { home: { rest: Rest | null; mult: number; notes: string[]; bucket: string | null }; away: { rest: Rest | null; mult: number; notes: string[]; bucket: string | null } };
};
export type RuleDef = {
  id: string; tier: RuleTier; title: string; desc: string; your_record: string | null; test: string; label: string;
  backtest: { fired?: number; picks?: Record<string, HitRec>; avoid?: Record<string, HitRec> };
  baseline: Record<string, number | null>;
  upcoming: { fixture: FixtureMeta; text: string; picks: RuleLeg[]; avoid: RuleLeg[] }[];
};
export type RulesPage = {
  rules: RuleDef[]; seasons: string; thresholds: Record<string, number>;
  effects: { momentum: { att: number; def: number; n: number }; rest: Record<string, { n: number; att: number; def: number }> };
};
export type Market = { key: string; name: string; selections: Selection[] };

export type BetCardData = {
  id: string; fixture: FixtureMeta; family: string; group: string; title: string;
  lines: number[] | null; options: { key: string; label: string }[];
  market_for_line: Record<string, string>; default: string; selections: Record<string, Selection>;
};

export type Bucket = {
  id?: string; title?: string; n: number; home_win?: number; draw?: number; away_win?: number;
  btts?: number; over25?: number; avg_goals?: number; home_goals?: number; away_goals?: number;
};
export type PhaseSplit = {
  n: number; goals_for?: number; goals_against?: number; points?: number;
  season_goals_for?: number; season_goals_against?: number; season_points?: number; att: number; def: number;
  key?: string; label?: string;
};
export type RecentRow = {
  date: string; season: string; opponent: string; venue: 'H' | 'A'; gf: number; ga: number; total: number;
  result: 'W' | 'D' | 'L'; shots?: number; sot?: number; corners?: number; cards?: number;
  match_corners?: number; match_cards?: number;
};
export type StyleRecord = { tier: string; played: number; w: number; d: number; l: number; gf: number; ga: number; season: string };
export type Insight = { team: string; text: string; strength: number };
export type MatchSide = TeamMeta & {
  style: string; style_description: string; traits: string[]; tier: string;
  rating: { attack: number; defence: number };
  current: { played: number; w: number; d: number; l: number; gf: number; ga: number; points: number } | null;
  style_record: StyleRecord[];
};
export type Factor = { label: string; text: string; lean: 'home' | 'away' | 'neutral' };

export type MatchDetail = {
  fixture: FixtureMeta;
  home: MatchSide; away: MatchSide;
  xg: { home: number; away: number };
  markets: Market[];
  correct_score: Record<string, number>;
  explain: { summary: string; factors: Factor[]; cautions: string[] };
  patterns: {
    home_style: string; away_style: string; home_tier: string; away_tier: string;
    league: Record<string, number>; patterns: Bucket[]; adj_home: number; adj_away: number; patterns_note: string;
    phase: { key: string; label: string }; phase_home: PhaseSplit; phase_away: PhaseSplit;
  };
  insights: { home: Insight[]; away: Insight[] };
  recent: { home: RecentRow[]; away: RecentRow[] };
  h2h: { date: string; home: string; away: string; hg: number; ag: number }[];
  odds: { source: 'live' | 'demo'; provider: string; books: { key: string; title: string }[]; updated: string | null; note?: string };
  rules: RuleFired[];
  checks: Checks;
  news?: MatchNews;
};

export type TeamRow = TeamMeta & {
  style: string; traits: string[]; tier: string; rating: { attack: number; defence: number };
  points: number; played: number; gd: number;
};

export type SeasonRow = {
  season: string; position: number; played: number; points: number; style: string | null; traits: string[];
  per_game: Record<string, number>; z: Record<string, number>;
};

export type TeamProfile = MatchSide & {
  style_season: string | null; history: SeasonRow[]; phases: PhaseSplit[]; recent: RecentRow[];
  synopsis: { synopsis: string; strengths: string[]; weaknesses: string[]; betting_angles: string[]; source: string; error?: string };
};

export type Status = {
  today: string; seasons: string[]; matches: number; upcoming: number; last_result: string | null;
  live_odds: boolean; odds_quota: { remaining: string | null; used: string | null; last_call: string | null };
  ai: boolean; ai_model: string | null; player_bets: boolean;
  live_scores?: { source: string | null; error: string | null; espn: boolean; backup: boolean };
  europe?: {
    teams: string[]; games: number;
    health: { updated: string | null; games: number; by_comp: Record<string, number>; errors: string[] };
    recent: { date: string; team: string; comp: string; opp: string | null; score: { home: number | null; away: number | null } | null }[];
  };
};

export type LiveState = 'pre' | 'in' | 'ht' | 'post' | 'off';
export type Side = 'home' | 'away';
export type LiveEvent = { minute: number | null; added: number; clock: string | null; type: string; side: Side | null; player: string | null; text?: string };
export type TeamStats = Partial<Record<'possession' | 'shots' | 'shots_on_target' | 'corners' | 'fouls' | 'yellow' | 'red' | 'saves' | 'offsides', number>>;
export type Probs3 = { home: number; draw: number; away: number };
export type LiveGame = {
  fixture: FixtureMeta; fixture_id: string; state: LiveState; clock: string | null; minute: number | null; kickoff: string | null;
  score: { home: number | null; away: number | null }; reds: { home: number; away: number };
  ht: { home: number; away: number } | null; events: LiveEvent[];
  pre: Probs3; now: Probs3; next_goal: { home: number; away: number; none: number } | null;
  stats: { home: TeamStats; away: TeamStats };
};
export type LiveList = { games: LiveGame[]; poll_seconds: number; source: string | null; error: string | null; next: FixtureMeta | null; backup: boolean; espn: boolean };
export type LiveDetail = LiveGame & {
  events_all: LiveEvent[];
  lineups: Partial<Record<Side, { formation: string | null; starters: { name: string; pos: string; number: string }[] }>>;
  markets: { key: string; name: string; selections: { selection: string; label: string; pre: number; now: number; fair_now: number | null; result: 'won' | 'lost' | null }[] }[];
  reasons: string[]; remaining_xg: { home: number; away: number }; poll_seconds: number; source: string;
};

export type LegIn = { fixture_id: string; market: string; selection: string; bookmaker?: string | null; odds?: number | null };
export type PricedLeg = Selection & {
  leg_id: string; match: string; date: string; odds: number; bookmaker: string | null; bookmaker_title: string;
  book_titles: Record<string, string>;
  implied_prob: number; edge_pct: number;
  live?: { state: LiveState; clock: string | null; score: { home: number | null; away: number | null }; prob_now: number; result: 'won' | 'lost' | null };
};
export type Verdict = {
  overall_verdict: 'back' | 'lean' | 'avoid'; overall_confidence: number; headline: string; summary: string;
  picks: { pick_id: string; verdict: 'back' | 'lean' | 'avoid'; confidence: number; reasoning: string }[];
  risks: string[]; source: 'claude' | 'rules'; model?: string; error?: string;
};
export type PricedSlip = {
  legs: PricedLeg[];
  combined: {
    odds: number; implied_prob: number; model_prob: number; fair_odds: number | null; edge_pct: number;
    expected_value: number; returns: number | null;
    same_game: { match: string; legs: number; joint_prob: number; naive_prob: number }[];
    live_prob: number | null;
  };
  bookmakers: { book: string; title: string; odds: number }[];
  odds_source: 'live' | 'demo' | 'none';
  verdict?: Verdict;
};

export type CardQuery = { fixtures?: string[]; groups?: string[]; min_prob?: number; sort?: string; days?: number; rules?: boolean; drop?: string[]; tiers?: string[] };

export type PlanPick = {
  fixture: FixtureMeta; market: string; selection: string; label: string; market_name: string; model_prob: number;
  best?: { book: string; title: string; price: number } | null; confidence: Confidence; reason: string; number_one: boolean;
};
export type WeekPlan = { bankers: PlanPick[]; stars: PlanPick[]; safe: PlanPick[]; medium: PlanPick[]; wins_only: PlanPick[] };

export const api = {
  status: () => req<Status>(c('/api/status')),
  refreshOdds: () => req<Status>('/api/odds/refresh', { method: 'POST' }),
  fixtures: (days = 21) => req<Fixture[]>(c(`/api/fixtures?days=${days}`)),
  match: (id: string) => req<MatchDetail>(`/api/matches/${encodeURIComponent(id)}`),
  suggestions: (days = 7, comp?: 'PL' | 'UCL') =>
    req<{ suggestions: Suggestion[] }>(`/api/diary/suggestions?days=${days}${comp && comp !== 'PL' ? `&comp=${comp}` : ''}`),
  settle: (legs: { fixture_id: string; date: string; home: string; away: string; market: string; selection: string }[]) =>
    req<{ results: { status: 'won' | 'lost' | 'pending'; score?: string }[] }>('/api/settle', { method: 'POST', body: JSON.stringify({ legs }) }),
  news: (id: string) => req<MatchNews>(`/api/matches/${encodeURIComponent(id)}/news`),
  newsAi: (id: string, force = false) =>
    req<MatchNews>(`/api/matches/${encodeURIComponent(id)}/news/ai${force ? '?force=true' : ''}`, { method: 'POST' }),
  cards: (q: CardQuery) => {
    const p = new URLSearchParams();
    if (q.fixtures?.length) p.set('fixtures', q.fixtures.join(','));
    if (q.groups?.length) p.set('groups', q.groups.join(','));
    if (q.min_prob) p.set('min_prob', String(q.min_prob));
    p.set('sort', q.sort ?? 'chance');
    p.set('days', String(q.days ?? 10));
    if (q.rules) p.set('rules', 'true');
    if (q.drop?.length) p.set('drop', q.drop.join(','));
    if (q.tiers?.length) p.set('tiers', q.tiers.join(','));
    return req<{ groups: string[]; cards: BetCardData[] }>(c(`/api/cards?${p}`));
  },
  live: () => req<LiveList>(c('/api/live')),
  liveMatch: (id: string) => req<LiveDetail>(`/api/live/${encodeURIComponent(id)}`),
  teams: () => req<TeamRow[]>(c('/api/teams')),
  team: (name: string) => req<TeamProfile>(c(`/api/teams/${encodeURIComponent(name)}`)),
  price: (legs: LegIn[], stake?: number) =>
    req<PricedSlip>('/api/slip/price', { method: 'POST', body: JSON.stringify({ legs, stake }) }),
  analyse: (legs: LegIn[], stake?: number) =>
    req<PricedSlip>('/api/slip/analyse', { method: 'POST', body: JSON.stringify({ legs, stake }) }),
  rules: () => req<RulesPage>(c('/api/rules')),
  plan: (q: { days?: number; drop?: string[]; number_one?: string[] } = {}) =>
    req<WeekPlan>(c(`/api/plan?days=${q.days ?? 7}&drop=${encodeURIComponent((q.drop ?? []).join(','))}&number_one=${encodeURIComponent((q.number_one ?? []).join(','))}`)),
  auto: (body: { target_odds: number; legs: number; fixtures?: string[]; groups?: string[]; min_prob?: number; rules_only?: boolean; tiers?: string[]; drop_families?: string[] }) =>
    req<PricedSlip>(c('/api/slip/auto'), { method: 'POST', body: JSON.stringify(body) }),
};
