import AsyncStorage from '@react-native-async-storage/async-storage';
import React, { createContext, useContext, useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { setCurrentFormat, type OddsFormat } from './oddsFmt';
import { C } from './theme';

export { toFraction, type OddsFormat } from './oddsFmt';



const STORE = 'pl-edge-odds-format';
const Ctx = createContext<{ format: OddsFormat; setFormat: (f: OddsFormat) => void }>({
  format: 'decimal',
  setFormat: () => {},
});

// Screens that show prices call useOddsFormat() so they redraw when it is switched.
export function OddsFormatProvider({ children }: { children: React.ReactNode }) {
  const [format, setState] = useState<OddsFormat>('decimal');
  useEffect(() => {
    AsyncStorage.getItem(STORE)
      .then((v) => {
        if (v === 'fraction' || v === 'decimal') {
          setCurrentFormat(v);
          setState(v);
        }
      })
      .catch(() => {});
  }, []);
  const setFormat = (f: OddsFormat) => {
    setCurrentFormat(f);
    setState(f);
    AsyncStorage.setItem(STORE, f).catch(() => {});
  };
  return <Ctx.Provider value={{ format, setFormat }}>{children}</Ctx.Provider>;
}

export const useOddsFormat = () => useContext(Ctx);

/** Two big buttons: "2.50" or "6/4". */
export function OddsToggle() {
  const { format, setFormat } = useOddsFormat();
  const opt = (f: OddsFormat, title: string, example: string) => {
    const on = format === f;
    return (
      <Pressable onPress={() => setFormat(f)} style={[st.opt, on && st.optOn]} accessibilityRole="button" accessibilityState={{ selected: on }}>
        <Text style={[st.title, on && st.titleOn]}>{title}</Text>
        <Text style={[st.example, on && st.exampleOn]}>{example}</Text>
      </Pressable>
    );
  };
  return (
    <View style={st.wrap}>
      <Text style={st.label}>Show odds as</Text>
      <View style={st.row}>
        {opt('fraction', 'Fractions', 'like 6/4')}
        {opt('decimal', 'Decimals', 'like 2.50')}
      </View>
    </View>
  );
}

const st = StyleSheet.create({
  wrap: { gap: 6 },
  label: { color: C.sub, fontSize: 13, fontWeight: '700' },
  row: { flexDirection: 'row', backgroundColor: C.card, borderRadius: 14, borderWidth: 1, borderColor: C.line, padding: 4, gap: 4 },
  opt: { flex: 1, alignItems: 'center', paddingVertical: 8, borderRadius: 10 },
  optOn: { backgroundColor: C.accent },
  title: { color: C.ink, fontSize: 16, fontWeight: '800' },
  titleOn: { color: '#04110D' },
  example: { color: C.faint, fontSize: 12, fontWeight: '600', marginTop: 1 },
  exampleOn: { color: '#0B3B2F' },
});
