import AsyncStorage from '@react-native-async-storage/async-storage';
import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import type { LegIn, Selection } from './api';

export type SlipLeg = {
  key: string; // fixture|market|selection
  fixture_id: string;
  market: string;
  selection: string;
  label: string;
  market_name: string;
  match: string;
  bookmaker: string | null; // null = best price
  odds?: number | null; // custom price typed by the user
};

export type SavedSlip = { id: string; name: string; created: string; legs: SlipLeg[]; stake: string };

type Ctx = {
  legs: SlipLeg[];
  stake: string;
  setStake: (s: string) => void;
  add: (s: Selection, match: string) => void;
  addMany: (legs: SlipLeg[]) => void;
  remove: (key: string) => void;
  update: (key: string, patch: Partial<SlipLeg>) => void;
  has: (key: string) => boolean;
  clear: () => void;
  saved: SavedSlip[];
  save: (name: string) => void;
  load: (id: string) => void;
  deleteSaved: (id: string) => void;
  favourites: string[];
  toggleFav: (id: string) => void;
};

const SlipCtx = createContext<Ctx | null>(null);
const STORE = 'pl-edge-v2';

export const legKey = (fixture: string, market: string, selection: string) => `${fixture}|${market}|${selection}`;
export const toLegIn = (l: SlipLeg): LegIn => ({
  fixture_id: l.fixture_id, market: l.market, selection: l.selection, bookmaker: l.bookmaker, odds: l.odds ?? null,
});

export function SlipProvider({ children }: { children: React.ReactNode }) {
  const [legs, setLegs] = useState<SlipLeg[]>([]);
  const [stake, setStake] = useState('10');
  const [saved, setSaved] = useState<SavedSlip[]>([]);
  const [favourites, setFavs] = useState<string[]>([]);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(STORE)
      .then((raw) => {
        if (!raw) return;
        const s = JSON.parse(raw);
        setLegs(s.legs ?? []);
        setStake(s.stake ?? '10');
        setSaved(s.saved ?? []);
        setFavs(s.favourites ?? []);
      })
      .catch(() => {})
      .finally(() => setReady(true));
  }, []);
  useEffect(() => {
    if (ready) AsyncStorage.setItem(STORE, JSON.stringify({ legs, stake, saved, favourites })).catch(() => {});
  }, [legs, stake, saved, favourites, ready]);

  const value = useMemo<Ctx>(() => {
    // one selection per market per match: adding "Under 2.5" replaces "Over 2.5"
    const put = (l: SlipLeg) =>
      setLegs((cur) => [...cur.filter((x) => !(x.fixture_id === l.fixture_id && x.market === l.market)), l]);
    return {
      legs, stake, setStake, saved, favourites,
      add: (s, match) =>
        put({
          key: legKey(s.fixture_id, s.market, s.selection), fixture_id: s.fixture_id, market: s.market,
          selection: s.selection, label: s.label, market_name: s.market_name, match, bookmaker: null,
        }),
      addMany: (ls) => setLegs(ls),
      remove: (key) => setLegs((cur) => cur.filter((x) => x.key !== key)),
      update: (key, patch) => setLegs((cur) => cur.map((x) => (x.key === key ? { ...x, ...patch } : x))),
      has: (key) => legs.some((x) => x.key === key),
      clear: () => setLegs([]),
      save: (name) =>
        setSaved((cur) => [{ id: String(Date.now()), name, created: new Date().toISOString(), legs, stake }, ...cur]),
      load: (id) => {
        const s = saved.find((x) => x.id === id);
        if (s) {
          setLegs(s.legs);
          setStake(s.stake);
        }
      },
      deleteSaved: (id) => setSaved((cur) => cur.filter((x) => x.id !== id)),
      toggleFav: (id) => setFavs((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id])),
    };
  }, [legs, stake, saved, favourites]);

  return <SlipCtx.Provider value={value}>{children}</SlipCtx.Provider>;
}

export function useSlip() {
  const c = useContext(SlipCtx);
  if (!c) throw new Error('useSlip outside SlipProvider');
  return c;
}
