import AsyncStorage from '@react-native-async-storage/async-storage';
import { api, Suggestion } from '@/lib/api';

/** The results diary lives on this phone (like saved slips). Every bet the app suggests is logged with the
 * factors behind it, the snapshot is refreshed until kick-off, and each bet is settled after the game. */
export type DiaryEntry = Suggestion & {
  logged: string; status: 'pending' | 'won' | 'lost'; score?: string;
  verdict?: 'style' | 'luck'; // Andre's call on a loss: the read was wrong (style) or the ball wasn't kind (bad luck)
};

const STORE = 'pl-edge-diary-v1';

export async function loadDiary(): Promise<DiaryEntry[]> {
  try {
    const raw = await AsyncStorage.getItem(STORE);
    return raw ? (JSON.parse(raw) as DiaryEntry[]) : [];
  } catch {
    return [];
  }
}

async function save(d: DiaryEntry[]) {
  try { await AsyncStorage.setItem(STORE, JSON.stringify(d)); } catch {}
}

const started = (e: { date: string; time: string }) => {
  const k = new Date(`${e.date}T${e.time || '15:00'}:00`);
  return Date.now() >= k.getTime();
};

/** Log this week's suggestions and settle finished ones. Safe to call often. */
export async function syncDiary(): Promise<DiaryEntry[]> {
  let diary = await loadDiary();
  const byKey = new Map(diary.map((e) => [e.key, e]));
  let live: Set<string> | null = null;
  try {
    // both competitions, so a Champions League pick isn't dropped while the app shows the Premier League
    const [pl, ucl] = await Promise.all([api.suggestions(7, 'PL'), api.suggestions(7, 'UCL')]);
    const suggestions = [...pl.suggestions, ...ucl.suggestions];
    live = new Set(suggestions.map((s) => s.key));
    for (const s of suggestions) {
      const old = byKey.get(s.key);
      if (!old) byKey.set(s.key, { ...s, logged: new Date().toISOString(), status: 'pending' });
      else if (old.status === 'pending' && !started(old)) byKey.set(s.key, { ...old, ...s }); // latest snapshot before kick-off
    }
  } catch {}
  diary = [...byKey.values()];
  const due = diary.filter((e) => e.status === 'pending' && started(e));
  if (due.length) {
    try {
      const { results } = await api.settle(due.map(({ fixture_id, date, home, away, market, selection }) => ({ fixture_id, date, home, away, market, selection })));
      due.forEach((e, i) => {
        const r = results[i];
        if (r && r.status !== 'pending') Object.assign(e, { status: r.status, score: r.score });
      });
    } catch {}
  }
  // a pick that stopped being suggested before kick-off is dropped, so the record only counts final calls
  if (live) diary = diary.filter((e) => e.status !== 'pending' || started(e) || live!.has(e.key));
  diary.sort((a, b) => (b.date + b.time).localeCompare(a.date + a.time));
  await save(diary);
  return diary;
}

/** Tag a loss as style or bad luck (tap again to clear). */
export async function setVerdict(key: string, verdict: 'style' | 'luck'): Promise<DiaryEntry[]> {
  const d = await loadDiary();
  const e = d.find((x) => x.key === key);
  if (e) e.verdict = e.verdict === verdict ? undefined : verdict;
  await save(d);
  return d;
}

/** The most recent round: settled bets from the last 7 days before the latest result. */
export function lastRound(d: DiaryEntry[]): DiaryEntry[] {
  const settled = d.filter((e) => e.status !== 'pending');
  if (!settled.length) return [];
  const latest = settled.map((e) => e.date).sort().pop()!;
  const from = new Date(new Date(`${latest}T12:00:00`).getTime() - 6 * 86400000).toISOString().slice(0, 10);
  return settled.filter((e) => e.date >= from);
}

export type FactorRow = { label: string; won: number; n: number };

/** Hit rate of settled bets by factor: which signals actually win. */
export function factorTable(d: DiaryEntry[]): FactorRow[] {
  const rows = new Map<string, FactorRow>();
  const bump = (label: string, won: boolean) => {
    const r = rows.get(label) ?? { label, won: 0, n: 0 };
    r.n += 1; r.won += won ? 1 : 0;
    rows.set(label, r);
  };
  for (const e of d) {
    if (e.status === 'pending') continue;
    const won = e.status === 'won';
    bump('All suggested bets', won);
    e.rules.forEach((r) => bump(`Rule: ${r}`, won));
    if (e.why === 'confidence') bump('Confidence meter only (no rule)', won);
    bump(`Meter: ${e.confidence.level}`, won);
    e.confidence.factors.forEach((f) => bump(`${f.tone === 'for' ? '+' : '−'} ${f.label}`, won));
    e.news.forEach((k) => bump(`News flag: ${k}`, won));
  }
  return [...rows.values()].sort((a, b) => b.n - a.n);
}
