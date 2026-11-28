import React from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextStyle, View, ViewStyle } from 'react-native';
import { C, pct } from '@/lib/theme';
import type { Insight } from '@/lib/api';

export function Card({ children, style }: { children: React.ReactNode; style?: ViewStyle | ViewStyle[] }) {
  return <View style={[s.card, style as ViewStyle]}>{children}</View>;
}

export function H({ children, right }: { children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <View style={s.hRow}>
      <Text style={s.h}>{children}</Text>
      {right}
    </View>
  );
}

export function SectionTitle({ children }: { children: React.ReactNode }) {
  return <Text style={s.section}>{children}</Text>;
}

export function Sub({ children, style }: { children: React.ReactNode; style?: TextStyle | TextStyle[] }) {
  return <Text style={[s.sub, style as TextStyle]}>{children}</Text>;
}

export function Pill({ text, colour = C.accent, soft = C.accentSoft }: { text: string; colour?: string; soft?: string }) {
  return (
    <View style={[s.pill, { backgroundColor: soft }]}>
      <Text style={[s.pillText, { color: colour }]}>{text}</Text>
    </View>
  );
}

export function Chip({ label, active, onPress, accent }: { label: string; active?: boolean; onPress?: () => void; accent?: boolean }) {
  return (
    <Pressable onPress={onPress} style={[s.chip, active && s.chipOn, accent && s.chipAccent]}>
      <Text style={[s.chipText, (active || accent) && { color: C.accent }]}>{label}</Text>
    </Pressable>
  );
}

/** Small round crest: team colour with its three-letter code. */
export function Crest({ short, colour, size = 28 }: { short: string; colour: string; size?: number }) {
  return (
    <View style={[s.crest, { width: size, height: size, borderRadius: size / 2, borderColor: colour }]}>
      <View style={[StyleSheet.absoluteFill, { backgroundColor: colour, opacity: 0.22, borderRadius: size / 2 }]} />
      <Text style={[s.crestText, { fontSize: size * 0.3 }]}>{short}</Text>
    </View>
  );
}

export function Segmented<T extends string>({
  options, value, onChange,
}: { options: { key: T; label: string }[]; value: T; onChange: (k: T) => void }) {
  return (
    <View style={s.seg}>
      {options.map((o) => (
        <Pressable key={o.key} onPress={() => onChange(o.key)} style={[s.segItem, value === o.key && s.segOn]}>
          <Text style={[s.segText, value === o.key && s.segTextOn]} numberOfLines={1}>{o.label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function RoundBtn({ label, onPress, disabled, size = 40 }: { label: string; onPress: () => void; disabled?: boolean; size?: number }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} style={[s.round, { width: size, height: size, borderRadius: size / 2 }, disabled && { opacity: 0.35 }]}>
      <Text style={s.roundText}>{label}</Text>
    </Pressable>
  );
}

/** Green/red bars for recent hits; home and away groups split by a gap. */
export function HitBars({ home, away }: { home: boolean[]; away: boolean[] }) {
  const bar = (h: boolean, i: number) => <View key={i} style={[s.hit, { backgroundColor: h ? C.green : C.red }]} />;
  return (
    <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 2 }}>
      {home.map(bar)}
      {home.length > 0 && away.length > 0 && <View style={{ width: 4 }} />}
      {away.map(bar)}
    </View>
  );
}

export function ProbBar({ home, draw, away, homeColour, awayColour }: {
  home: number; draw: number; away: number; homeColour: string; awayColour: string;
}) {
  return (
    <View>
      <View style={s.probBar}>
        <View style={{ flex: home, backgroundColor: homeColour }} />
        <View style={{ flex: draw, backgroundColor: C.faint }} />
        <View style={{ flex: away, backgroundColor: awayColour }} />
      </View>
      <View style={s.probLabels}>
        <Text style={s.probText}>{pct(home)}</Text>
        <Text style={s.probText}>Draw {pct(draw)}</Text>
        <Text style={s.probText}>{pct(away)}</Text>
      </View>
    </View>
  );
}

export function InsightList({ items, colour }: { items: Insight[]; colour: string }) {
  if (!items.length) return null;
  return (
    <View style={{ gap: 8 }}>
      {items.map((i) => (
        <View key={i.text} style={[s.insight, { borderLeftColor: colour }]}>
          <Text style={s.insightText}>{i.text}</Text>
        </View>
      ))}
    </View>
  );
}

export function FormDots({ results }: { results: string[] }) {
  const col: Record<string, string> = { W: C.green, D: C.faint, L: C.red };
  return (
    <View style={{ flexDirection: 'row', gap: 4 }}>
      {results.map((r, i) => (
        <View key={i} style={[s.dot, { backgroundColor: col[r] }]}>
          <Text style={s.dotText}>{r}</Text>
        </View>
      ))}
    </View>
  );
}

export function Loading() {
  return (
    <View style={s.center}>
      <ActivityIndicator color={C.accent} />
    </View>
  );
}

export function ErrorView({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <View style={s.center}>
      <Text style={s.errTitle}>Couldn't load data</Text>
      <Sub style={{ textAlign: 'center', marginBottom: 12 }}>{error}. Is the server running?</Sub>
      {onRetry && <Button title="Try again" onPress={onRetry} />}
    </View>
  );
}

export function Button({ title, onPress, disabled, tone = 'primary', style }: {
  title: string; onPress: () => void; disabled?: boolean; tone?: 'primary' | 'ghost'; style?: ViewStyle;
}) {
  return (
    <Pressable onPress={onPress} disabled={disabled} style={[s.btn, tone === 'ghost' && s.btnGhost, disabled && { opacity: 0.5 }, style]}>
      <Text style={[s.btnText, tone === 'ghost' && { color: C.ink }]}>{title}</Text>
    </Pressable>
  );
}

export const s = StyleSheet.create({
  card: { backgroundColor: C.card, borderRadius: 18, padding: 16, borderWidth: 1, borderColor: C.line },
  hRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 },
  h: { fontSize: 17, fontWeight: '800', color: C.ink },
  section: { fontSize: 15, fontWeight: '800', color: C.sub, textAlign: 'center', letterSpacing: 0.4, marginTop: 8, marginBottom: 2 },
  sub: { fontSize: 13, color: C.sub, lineHeight: 19 },
  pill: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 999, alignSelf: 'flex-start' },
  pillText: { fontSize: 11, fontWeight: '700' },
  chip: { paddingHorizontal: 14, paddingVertical: 9, borderRadius: 12, borderWidth: 1, borderColor: C.line, backgroundColor: C.card },
  chipOn: { borderColor: C.accentLine, backgroundColor: C.accentSoft },
  chipAccent: { borderColor: C.accentLine, backgroundColor: C.accentSoft },
  chipText: { fontSize: 14, fontWeight: '700', color: C.ink },
  crest: { alignItems: 'center', justifyContent: 'center', borderWidth: 1.5, overflow: 'hidden' },
  crestText: { color: C.ink, fontWeight: '800' },
  seg: { flexDirection: 'row', backgroundColor: C.card, borderRadius: 12, padding: 3, borderWidth: 1, borderColor: C.line },
  segItem: { flex: 1, paddingVertical: 8, alignItems: 'center', borderRadius: 9 },
  segOn: { backgroundColor: C.accentSoft },
  segText: { fontSize: 13, color: C.sub, fontWeight: '700' },
  segTextOn: { color: C.accent },
  round: { borderWidth: 1, borderColor: C.line, alignItems: 'center', justifyContent: 'center', backgroundColor: C.bg },
  roundText: { fontSize: 20, color: C.accent, fontWeight: '500', marginTop: -2 },
  hit: { width: 4, height: 14, borderRadius: 1 },
  probBar: { flexDirection: 'row', height: 8, borderRadius: 4, overflow: 'hidden', gap: 2 },
  probLabels: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 6 },
  probText: { fontSize: 12, color: C.sub, fontWeight: '700' },
  insight: { backgroundColor: C.card2, borderLeftWidth: 3, borderRadius: 8, padding: 12 },
  insightText: { fontSize: 14, color: C.ink, lineHeight: 20 },
  dot: { width: 20, height: 20, borderRadius: 4, alignItems: 'center', justifyContent: 'center' },
  dotText: { color: C.bg, fontSize: 10, fontWeight: '900' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24, backgroundColor: C.bg },
  errTitle: { fontSize: 16, fontWeight: '700', color: C.ink, marginBottom: 6 },
  btn: { backgroundColor: C.accent, borderRadius: 14, paddingVertical: 14, paddingHorizontal: 22, alignItems: 'center' },
  btnGhost: { backgroundColor: C.card, borderWidth: 1, borderColor: C.line },
  btnText: { color: C.bg, fontWeight: '800', fontSize: 16 },
});
