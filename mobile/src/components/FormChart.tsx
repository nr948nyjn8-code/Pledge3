import React, { useMemo, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { C } from '@/lib/theme';
import type { RecentRow } from '@/lib/api';
import { Segmented } from './ui';

type Metric = 'total' | 'gf' | 'match_corners' | 'match_cards';
const METRICS: { key: Metric; label: string; lines: number[]; needsStats?: boolean }[] = [
  { key: 'total', label: 'Match goals', lines: [0.5, 1.5, 2.5, 3.5, 4.5] },
  { key: 'gf', label: 'Team goals', lines: [0.5, 1.5, 2.5] },
  { key: 'match_corners', label: 'Corners', lines: [7.5, 8.5, 9.5, 10.5, 11.5], needsStats: true },
  { key: 'match_cards', label: 'Cards', lines: [2.5, 3.5, 4.5, 5.5], needsStats: true },
];

/** Bar chart of recent matches against a line, like a prop-analysis view. */
export function FormChart({ rows, team }: { rows: RecentRow[]; team: string }) {
  const [n, setN] = useState<'5' | '10' | '15'>('10');
  const [metric, setMetric] = useState<Metric>('total');
  const def = METRICS.find((m) => m.key === metric)!;
  const [lineIdx, setLineIdx] = useState(2);
  const line = def.lines[Math.min(lineIdx, def.lines.length - 1)];

  const data = useMemo(() => {
    const src = def.needsStats ? rows.filter((r) => r[metric] != null) : rows;
    return src.slice(-Number(n));
  }, [rows, n, metric, def.needsStats]);

  const values = data.map((r) => (r[metric] as number) ?? 0);
  const max = Math.max(line + 1, ...values, 1);
  const overs = values.filter((v) => v > line).length;
  const H = 150;

  return (
    <View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
        {METRICS.map((m) => (
          <Pressable key={m.key} onPress={() => { setMetric(m.key); setLineIdx(m.key === 'total' ? 2 : 1); }}
            style={[st.chip, metric === m.key && st.chipOn]}>
            <Text style={[st.chipText, metric === m.key && { color: C.accent }]}>{m.label}</Text>
          </Pressable>
        ))}
      </View>
      <Segmented options={[{ key: '5', label: 'L5' }, { key: '10', label: 'L10' }, { key: '15', label: 'L15' }]} value={n} onChange={setN} />

      <Text style={st.summary}>
        The <Text style={{ fontWeight: '800', color: overs > data.length / 2 ? C.green : C.red }}>
          {overs > data.length / 2 ? 'Over' : 'Under'}
        </Text>{' '}
        hit <Text style={{ fontWeight: '800' }}>{overs > data.length / 2 ? overs : data.length - overs}/{data.length}</Text> in {team}'s last {data.length} at {line}
      </Text>

      {data.length === 0 ? (
        <Text style={st.empty}>No matches with this stat yet (corners and cards come from past seasons only).</Text>
      ) : (
        <View style={{ height: H + 34, marginTop: 8 }}>
          <View style={[st.line, { bottom: 34 + (line / max) * H }]}>
            <View style={st.lineTag}><Text style={st.lineTagText}>{line}</Text></View>
          </View>
          <View style={st.bars}>
            {data.map((r, i) => {
              const v = (r[metric] as number) ?? 0;
              return (
                <View key={i} style={st.barCol}>
                  <Text style={st.barVal}>{v}</Text>
                  <View style={[st.bar, { height: Math.max(4, (v / max) * H), backgroundColor: v > line ? C.green : C.red }]} />
                  <Text style={st.barLabel} numberOfLines={1}>{r.venue === 'A' ? '@' : ''}{r.opponent.slice(0, 3).toUpperCase()}</Text>
                </View>
              );
            })}
          </View>
        </View>
      )}

      <View style={st.lineRow}>
        <Text style={st.lineRowLabel}>Line</Text>
        <Pressable onPress={() => setLineIdx(Math.max(0, lineIdx - 1))} style={st.step}><Text style={st.stepText}>−</Text></Pressable>
        <Text style={st.lineValue}>{line}</Text>
        <Pressable onPress={() => setLineIdx(Math.min(def.lines.length - 1, lineIdx + 1))} style={st.step}><Text style={st.stepText}>+</Text></Pressable>
        <Text style={[st.lineRowLabel, { marginLeft: 'auto' }]}>Over {overs}/{data.length} ({data.length ? Math.round((100 * overs) / data.length) : 0}%)</Text>
      </View>
    </View>
  );
}

const st = StyleSheet.create({
  chip: { paddingHorizontal: 10, paddingVertical: 6, borderRadius: 999, backgroundColor: C.card2 },
  chipOn: { backgroundColor: C.accentSoft },
  chipText: { fontSize: 12, fontWeight: '700', color: C.sub },
  summary: { marginTop: 12, fontSize: 14, color: C.ink },
  empty: { marginTop: 16, color: C.sub, fontSize: 13 },
  bars: { flexDirection: 'row', alignItems: 'flex-end', height: '100%', gap: 4 },
  barCol: { flex: 1, alignItems: 'center', justifyContent: 'flex-end' },
  bar: { width: '80%', borderTopLeftRadius: 4, borderTopRightRadius: 4 },
  barVal: { fontSize: 10, color: C.sub, marginBottom: 2 },
  barLabel: { fontSize: 9, color: C.sub, marginTop: 4, height: 14 },
  line: { position: 'absolute', left: 0, right: 0, height: 0, borderTopWidth: 1.5, borderColor: C.ink, zIndex: 2 },
  lineTag: { position: 'absolute', left: -2, top: -11, backgroundColor: C.amber, borderRadius: 10, paddingHorizontal: 6, paddingVertical: 2 },
  lineTagText: { fontSize: 11, fontWeight: '800', color: C.ink },
  lineRow: { flexDirection: 'row', alignItems: 'center', gap: 10, marginTop: 12 },
  lineRowLabel: { fontSize: 13, color: C.sub, fontWeight: '600' },
  lineValue: { fontSize: 15, fontWeight: '800', color: C.ink, minWidth: 30, textAlign: 'center' },
  step: { width: 30, height: 30, borderRadius: 15, borderWidth: 1, borderColor: C.line, alignItems: 'center', justifyContent: 'center' },
  stepText: { fontSize: 18, color: C.ink },
});
