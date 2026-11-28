import React, { useEffect, useRef } from 'react';
import { Animated, StyleSheet, Text, View } from 'react-native';
import type { LiveEvent, LiveGame, Probs3, TeamStats } from '@/lib/api';
import { C, pct } from '@/lib/theme';

/** Red pulsing "LIVE 67'" tag, or HT / FT / kick-off time. */
export function LiveTag({ g }: { g: Pick<LiveGame, 'state' | 'clock' | 'kickoff'> }) {
  const pulse = useRef(new Animated.Value(1)).current;
  const on = g.state === 'in';
  useEffect(() => {
    if (!on) return;
    const a = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 0.3, duration: 700, useNativeDriver: true }),
      Animated.timing(pulse, { toValue: 1, duration: 700, useNativeDriver: true }),
    ]));
    a.start();
    return () => a.stop();
  }, [on, pulse]);
  if (g.state === 'in')
    return (
      <View style={[st.tag, { backgroundColor: C.redSoft, borderColor: C.red }]}>
        <Animated.View style={[st.dot, { opacity: pulse }]} />
        <Text style={[st.tagText, { color: C.red }]}>{g.clock ?? 'LIVE'}</Text>
      </View>
    );
  const text = g.state === 'ht' ? 'HALF TIME' : g.state === 'post' ? 'FULL TIME' : g.state === 'off' ? 'OFF' : kickTime(g.kickoff);
  const col = g.state === 'ht' ? C.amber : g.state === 'post' ? C.sub : C.accent;
  return (
    <View style={[st.tag, { borderColor: C.line }]}>
      <Text style={[st.tagText, { color: col }]}>{text}</Text>
    </View>
  );
}

export const kickTime = (iso: string | null) =>
  iso ? new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : 'TBC';

/** Three-way chance bar, with the pre-match figure underneath so you see the swing. */
export function ChanceShift({ pre, now, homeShort, awayShort, homeColour, awayColour }: {
  pre: Probs3; now: Probs3; homeShort: string; awayShort: string; homeColour: string; awayColour: string;
}) {
  const cols: [keyof Probs3, string, string][] = [['home', homeShort, homeColour], ['draw', 'Draw', C.faint], ['away', awayShort, awayColour]];
  return (
    <View style={{ gap: 6 }}>
      <View style={st.bar}>
        {cols.map(([k, , col]) => <View key={k} style={{ flex: Math.max(now[k], 0.001), backgroundColor: col === '#231F20' || col === '#241F20' ? '#666' : col }} />)}
      </View>
      <View style={{ flexDirection: 'row' }}>
        {cols.map(([k, label], i) => {
          const d = now[k] - pre[k];
          return (
            <View key={k} style={{ flex: 1, alignItems: i === 0 ? 'flex-start' : i === 2 ? 'flex-end' : 'center' }}>
              <Text style={st.chLabel}>{label}</Text>
              <Text style={st.chNow}>{pct(now[k])}</Text>
              <Text style={[st.chDelta, { color: Math.abs(d) < 0.005 ? C.faint : d > 0 ? C.green : C.red }]}>
                {Math.abs(d) < 0.005 ? `was ${pct(pre[k])}` : `${d > 0 ? '▲' : '▼'} from ${pct(pre[k])}`}
              </Text>
            </View>
          );
        })}
      </View>
    </View>
  );
}

const STAT_ROWS: [keyof TeamStats, string][] = [
  ['possession', 'Possession %'], ['shots', 'Shots'], ['shots_on_target', 'On target'], ['corners', 'Corners'],
  ['fouls', 'Fouls'], ['yellow', 'Yellow cards'], ['red', 'Red cards'], ['saves', 'Saves'], ['offsides', 'Offsides'],
];

export function StatBars({ home, away, homeColour, awayColour }: { home: TeamStats; away: TeamStats; homeColour: string; awayColour: string }) {
  const rows = STAT_ROWS.filter(([k]) => home[k] != null && away[k] != null);
  if (!rows.length) return <Text style={st.muted}>No match stats from the feed yet.</Text>;
  return (
    <View style={{ gap: 10 }}>
      {rows.map(([k, label]) => {
        const h = home[k] ?? 0, a = away[k] ?? 0, t = h + a || 1;
        return (
          <View key={k} style={{ gap: 4 }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
              <Text style={st.statVal}>{h}</Text>
              <Text style={st.statLabel}>{label}</Text>
              <Text style={st.statVal}>{a}</Text>
            </View>
            <View style={st.statBar}>
              <View style={{ flex: h / t || 0.001, backgroundColor: h >= a ? C.accent : C.faint, borderRadius: 3 }} />
              <View style={{ width: 3 }} />
              <View style={{ flex: a / t || 0.001, backgroundColor: a >= h ? C.accent : C.faint, borderRadius: 3 }} />
            </View>
          </View>
        );
      })}
    </View>
  );
}

const ICON: Record<string, string> = { goal: '⚽', penalty: '⚽', own_goal: '⚽', red: '🟥', yellow: '🟨', sub: '⇄', pen_miss: '✕', var: 'VAR' };
const WHAT: Record<string, string> = { penalty: ' (pen)', own_goal: ' (og)', pen_miss: ' missed pen' };

/** Match timeline: home events on the left, away on the right. */
export function Timeline({ events }: { events: LiveEvent[] }) {
  const shown = events.filter((e) => ICON[e.type]);
  if (!shown.length) return <Text style={st.muted}>Nothing yet.</Text>;
  return (
    <View style={{ gap: 8 }}>
      {shown.map((e, i) => {
        const txt = `${e.player ?? e.text ?? ''}${WHAT[e.type] ?? ''}`;
        const min = e.clock ?? (e.minute != null ? `${e.minute}'` : '');
        return (
          <View key={i} style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
            <View style={{ flex: 1, alignItems: 'flex-end' }}>{e.side === 'home' && <Text style={st.evText} numberOfLines={1}>{txt}</Text>}</View>
            <View style={st.evMid}>
              <Text style={st.evIcon}>{ICON[e.type]}</Text>
              <Text style={st.evMin}>{min}</Text>
            </View>
            <View style={{ flex: 1 }}>{e.side !== 'home' && <Text style={st.evText} numberOfLines={1}>{txt}</Text>}</View>
          </View>
        );
      })}
    </View>
  );
}

/** One-line goal list for compact cards: "Saka 23', Smith 55' (pen)". */
export function scorers(events: LiveEvent[], side: 'home' | 'away') {
  return events
    .filter((e) => ['goal', 'penalty', 'own_goal'].includes(e.type) && e.side === side)
    .map((e) => `${(e.player ?? '').split(' ').slice(-1)[0]} ${e.clock ?? `${e.minute}'`}${WHAT[e.type] ?? ''}`)
    .join(', ');
}

const st = StyleSheet.create({
  tag: { flexDirection: 'row', alignItems: 'center', gap: 6, borderWidth: 1, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, alignSelf: 'center' },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: C.red },
  tagText: { fontSize: 12, fontWeight: '900', letterSpacing: 0.5 },
  bar: { flexDirection: 'row', height: 8, borderRadius: 4, overflow: 'hidden', gap: 2 },
  chLabel: { fontSize: 11, color: C.sub, fontWeight: '700' },
  chNow: { fontSize: 18, color: C.ink, fontWeight: '800' },
  chDelta: { fontSize: 11, fontWeight: '700' },
  muted: { color: C.sub, fontSize: 13 },
  statVal: { color: C.ink, fontWeight: '800', fontSize: 14, minWidth: 30 },
  statLabel: { color: C.sub, fontSize: 12, fontWeight: '600' },
  statBar: { flexDirection: 'row', height: 6 },
  evMid: { width: 56, alignItems: 'center' },
  evIcon: { fontSize: 14, color: C.ink },
  evMin: { fontSize: 11, color: C.sub, fontWeight: '700' },
  evText: { color: C.ink, fontSize: 13, fontWeight: '600' },
});
