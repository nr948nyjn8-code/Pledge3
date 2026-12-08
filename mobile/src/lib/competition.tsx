import AsyncStorage from '@react-native-async-storage/async-storage';
import React, { createContext, useContext, useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { Segmented } from '@/components/ui';
import { C } from './theme';

/** Which competition the app is showing: the Premier League (default) or the Champions League. */
export type Comp = 'PL' | 'UCL';

export const COMP_NAME: Record<Comp, string> = { PL: 'Premier League', UCL: 'Champions League' };

const STORE = 'pl-edge-competition';
let current: Comp = 'PL';

/** For the API helpers: the competition right now (kept in step with the switch). */
export function currentComp(): Comp {
  return current;
}

const Ctx = createContext<{ comp: Comp; setComp: (c: Comp) => void }>({ comp: 'PL', setComp: () => {} });

export function CompetitionProvider({ children }: { children: React.ReactNode }) {
  const [comp, setState] = useState<Comp>('PL');
  useEffect(() => {
    AsyncStorage.getItem(STORE)
      .then((v) => {
        if (v === 'UCL' || v === 'PL') {
          current = v;
          setState(v);
        }
      })
      .catch(() => {});
  }, []);
  const setComp = (c: Comp) => {
    current = c;
    setState(c);
    AsyncStorage.setItem(STORE, c).catch(() => {});
  };
  return <Ctx.Provider value={{ comp, setComp }}>{children}</Ctx.Provider>;
}

export const useComp = () => useContext(Ctx);

/** The PL / UCL switch at the top of Home, Games, Live and Research. */
export function CompSwitch() {
  const { comp, setComp } = useComp();
  return (
    <View style={st.wrap}>
      <Segmented<Comp>
        options={[{ key: 'PL', label: 'Premier League' }, { key: 'UCL', label: 'Champions League' }]}
        value={comp}
        onChange={setComp}
      />
      {comp === 'UCL' && (
        <Text style={st.note}>
          No bookmaker odds for Champions League games (free odds plan). Prices shown are the model's fair price.
        </Text>
      )}
    </View>
  );
}

const st = StyleSheet.create({
  wrap: { gap: 6 },
  note: { color: C.amber, fontSize: 12, lineHeight: 16 },
});
