import { router } from 'expo-router';
import { useOddsFormat } from '@/lib/oddsFormat';
import React, { useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';
import { Crest, ErrorView, Loading, Pill, ProbBar, Segmented, Sub } from '@/components/ui';
import { api, Fixture, TeamRow } from '@/lib/api';
import { CompSwitch } from '@/lib/competition';
import { useApi } from '@/lib/useApi';
import { C, kickoff, odds } from '@/lib/theme';

export default function Research() {
  const [view, setView] = useState<'matches' | 'teams'>('matches');
  return (
    <View style={{ flex: 1, backgroundColor: C.bg }}>
      <View style={{ paddingHorizontal: 12, paddingTop: 4, gap: 8 }}>
        <CompSwitch />
        <Segmented options={[{ key: 'matches', label: 'Match previews' }, { key: 'teams', label: 'Teams' }]} value={view} onChange={setView} />
      </View>
      {view === 'matches' ? <Matches /> : <Teams />}
    </View>
  );
}

function Matches() {
  const q = useApi(() => api.fixtures(21));
  if (q.loading && !q.data) return <Loading />;
  if (q.error || !q.data) return <ErrorView error={q.error ?? 'No data'} onRetry={q.reload} />;
  return (
    <FlatList
      data={q.data}
      keyExtractor={(f) => f.id}
      contentContainerStyle={{ padding: 12, gap: 10, paddingBottom: 40 }}
      renderItem={({ item }) => <Preview f={item} />}
    />
  );
}

function Preview({ f }: { f: Fixture }) {
  useOddsFormat();
  return (
    <Pressable onPress={() => router.push(`/match/${encodeURIComponent(f.id)}`)} style={st.card}>
      <View style={st.row}>
        <Crest short={f.home.short} colour={f.home.colour} size={30} />
        <Text style={st.teams} numberOfLines={1}>{f.home.name} v {f.away.name}</Text>
        <Crest short={f.away.short} colour={f.away.colour} size={30} />
      </View>
      <Text style={st.when}>{kickoff(f.date, f.time)} · xG {f.xg.home.toFixed(1)}–{f.xg.away.toFixed(1)}</Text>
      <ProbBar {...f.probs} homeColour={f.home.colour} awayColour={f.away.colour} />
      <Text style={st.summary}>{f.summary}</Text>
      {f.odds_source !== 'none' && <View style={st.oddsRow}>
        {(['home', 'draw', 'away'] as const).map((k) => (
          <View key={k} style={st.oddsBox}>
            <Text style={st.oddsLabel}>{k === 'home' ? f.home.short : k === 'draw' ? 'Draw' : f.away.short}</Text>
            <Text style={st.oddsVal}>{odds(f.best_odds[k])}</Text>
          </View>
        ))}
      </View>}
    </Pressable>
  );
}

function Teams() {
  const q = useApi(() => api.teams());
  if (q.loading && !q.data) return <Loading />;
  if (q.error || !q.data) return <ErrorView error={q.error ?? 'No data'} onRetry={q.reload} />;
  return (
    <FlatList
      data={q.data}
      keyExtractor={(t) => t.name}
      contentContainerStyle={{ padding: 12, gap: 8, paddingBottom: 40 }}
      ListHeaderComponent={<Sub style={{ marginBottom: 6 }}>Attack and defence are model ratings (1.00 = league average; a lower defence number is better).</Sub>}
      renderItem={({ item, index }) => <TeamRowView t={item} pos={index + 1} />}
    />
  );
}

function TeamRowView({ t, pos }: { t: TeamRow; pos: number }) {
  return (
    <Pressable onPress={() => router.push(`/team/${encodeURIComponent(t.name)}`)} style={[st.card, st.row, { gap: 10 }]}>
      <Text style={st.pos}>{pos}</Text>
      <Crest short={t.short} colour={t.colour} size={32} />
      <View style={{ flex: 1 }}>
        <Text style={st.name}>{t.name}</Text>
        <View style={{ marginTop: 4 }}><Pill text={t.style} /></View>
      </View>
      <View style={{ alignItems: 'flex-end' }}>
        <Text style={st.name}>{t.points} pts</Text>
        <Text style={st.meta}>ATT {t.rating.attack.toFixed(2)} · DEF {t.rating.defence.toFixed(2)}</Text>
      </View>
    </Pressable>
  );
}

const st = StyleSheet.create({
  card: { backgroundColor: C.card, borderRadius: 18, borderWidth: 1, borderColor: C.line, padding: 14, gap: 10 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  teams: { flex: 1, color: C.ink, fontSize: 16, fontWeight: '800', textAlign: 'center' },
  when: { color: C.sub, fontSize: 12, textAlign: 'center' },
  summary: { color: C.ink, fontSize: 13.5, lineHeight: 19 },
  oddsRow: { flexDirection: 'row', gap: 8 },
  oddsBox: { flex: 1, flexDirection: 'row', justifyContent: 'space-between', backgroundColor: C.card2, borderRadius: 10, paddingHorizontal: 10, paddingVertical: 8 },
  oddsLabel: { color: C.sub, fontSize: 12, fontWeight: '700' },
  oddsVal: { color: C.ink, fontSize: 14, fontWeight: '800' },
  pos: { width: 20, fontSize: 13, fontWeight: '700', color: C.sub, textAlign: 'center' },
  name: { fontSize: 15, fontWeight: '700', color: C.ink },
  meta: { fontSize: 11, color: C.sub, marginTop: 2 },
});
