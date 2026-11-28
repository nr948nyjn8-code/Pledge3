import React, { useRef, useState } from 'react';
import { PanResponder, StyleSheet, Text, View } from 'react-native';
import { C } from '@/lib/theme';

export const ODDS_STEPS = [1.5, 2, 2.5, 3, 4, 5, 7.5, 10, 15, 20, 25];

/** Drag (or tap) to choose the target slip odds. */
export function OddsSlider({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  const [w, setW] = useState(1);
  const idx = Math.max(0, ODDS_STEPS.indexOf(value));
  const frac = idx / (ODDS_STEPS.length - 1);
  const wRef = useRef(1);
  wRef.current = w;
  const startX = useRef(0);

  const pick = (x: number) => {
    const f = Math.min(1, Math.max(0, x / wRef.current));
    onChange(ODDS_STEPS[Math.round(f * (ODDS_STEPS.length - 1))]);
  };

  const pan = useRef(
    PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderGrant: (e) => {
        startX.current = e.nativeEvent.locationX;
        pick(startX.current);
      },
      onPanResponderMove: (_, g) => pick(startX.current + g.dx),
    }),
  ).current;

  return (
    <View>
      <View style={st.wrap} onLayout={(e) => setW(e.nativeEvent.layout.width)} {...pan.panHandlers}>
        <View style={st.track} pointerEvents="none">
          <View style={[st.fill, { width: `${frac * 100}%` }]} />
          {ODDS_STEPS.map((_, i) => (
            <View key={i} style={[st.tick, { left: `${(i / (ODDS_STEPS.length - 1)) * 100}%` }]} />
          ))}
        </View>
        <View pointerEvents="none" style={[st.knob, { left: frac * w - 18 }]} />
      </View>
      <View style={st.labels} pointerEvents="none">
        {[2, 5, 10, 15, 20, 25].map((v) => (
          <Text key={v} style={[st.label, { left: `${(ODDS_STEPS.indexOf(v) / (ODDS_STEPS.length - 1)) * 100}%` }]}>{v}x</Text>
        ))}
      </View>
    </View>
  );
}

const st = StyleSheet.create({
  wrap: { height: 44, justifyContent: 'center', marginHorizontal: 18 },
  track: { height: 10, borderRadius: 5, backgroundColor: '#1B2A3A' },
  fill: { position: 'absolute', left: 0, top: 0, bottom: 0, borderRadius: 5, backgroundColor: C.accent },
  tick: { position: 'absolute', top: 3, width: 2, height: 4, marginLeft: -1, backgroundColor: '#5A6B7E', borderRadius: 1 },
  knob: { position: 'absolute', width: 36, height: 36, borderRadius: 18, backgroundColor: '#0D1A28', borderWidth: 2, borderColor: C.accent },
  labels: { height: 20, marginHorizontal: 18 },
  label: { position: 'absolute', marginLeft: -12, width: 24, textAlign: 'center', fontSize: 12, color: C.sub, fontWeight: '600' },
});
