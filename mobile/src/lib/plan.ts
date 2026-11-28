import AsyncStorage from '@react-native-async-storage/async-storage';
import { useEffect, useState } from 'react';

/** "My plan": the basics from Andre's rulebook, kept on this phone. Stakes per tier, free bets, when he
 * analyses, his Number One teams and the markets he has dropped. Dropped markets are left out of Games,
 * the auto-built slip and the weekly plan. */
export type PlanSettings = {
  stakes: { banker: string; star: string; safe: string; medium: string; wins: string };
  freeBets: string;
  when: string;
  numberOne: string[];
  dropped: string[]; // market families
};

export const DEFAULT_PLAN: PlanSettings = {
  stakes: { banker: '', star: '', safe: '', medium: '', wins: '' },
  freeBets: '',
  when: '',
  numberOne: [],
  dropped: [],
};

/** Markets that can be dropped. Team goals covers both sides. */
export const DROPPABLE: { key: string; label: string; families: string[] }[] = [
  { key: 'result', label: 'Match result', families: ['result'] },
  { key: 'double_chance', label: 'Double chance', families: ['double_chance'] },
  { key: 'total', label: 'Total goals', families: ['total'] },
  { key: 'btts', label: 'Both teams to score', families: ['btts'] },
  { key: 'team_goals', label: 'Team goals', families: ['home_goals', 'away_goals'] },
  { key: 'clean_sheet', label: 'Clean sheet', families: ['clean_sheet'] },
  { key: 'win_to_nil', label: 'Win to nil', families: ['win_to_nil'] },
];

export const droppedFamilies = (p: PlanSettings) =>
  DROPPABLE.filter((d) => p.dropped.includes(d.key)).flatMap((d) => d.families);

const STORE = 'pl-edge-plan-v1';
let current: PlanSettings = DEFAULT_PLAN;
let loaded = false;
const subs = new Set<(p: PlanSettings) => void>();

async function load() {
  if (loaded) return current;
  try {
    const raw = await AsyncStorage.getItem(STORE);
    if (raw) {
      const p = JSON.parse(raw);
      current = { ...DEFAULT_PLAN, ...p, stakes: { ...DEFAULT_PLAN.stakes, ...(p.stakes ?? {}) } };
    }
  } catch {}
  loaded = true;
  return current;
}

export async function savePlan(p: PlanSettings) {
  current = p;
  subs.forEach((f) => f(p));
  try { await AsyncStorage.setItem(STORE, JSON.stringify(p)); } catch {}
}

/** The saved plan, plus whether it has loaded from the phone yet. */
export function usePlan(): [PlanSettings, boolean] {
  const [p, setP] = useState(current);
  const [ready, setReady] = useState(loaded);
  useEffect(() => {
    subs.add(setP);
    load().then((x) => { setP(x); setReady(true); });
    return () => { subs.delete(setP); };
  }, []);
  return [p, ready];
}
