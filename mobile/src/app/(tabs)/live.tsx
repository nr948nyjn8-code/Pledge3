import { router } from 'expo-router';
import React from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { ChanceShift, LiveTag, scorers } from '@/components/live';
import { Card, Crest, ErrorView, Loading, Sub } from '@/components/ui';
import { api, LiveGame } from '@/lib/api';
import { COMP_NAME, CompSwitch, useComp } from '@/lib/competition';
import { usePoll } from '@/lib/usePoll';
import { C, kickoff, pct } from '@/lib/theme';

export default function Live() {
  const { comp } = useComp();
  const q = usePoll(() => api.live());
  if (q.loading && !q.data) return <Loading />;
  if (q.error && !q.data) return <ErrorView error={q.error} onRetry={q.reload} />;
  const d = q.data!;
  const on = d.games.filter((g) => g.state === 'in' || g.state === 'ht');
  const later = d.games.filter((g) => g.state === 'pre');
  const done = d.games.filter((g) => g.state === 'post');

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg }} edges={['top']}>
      <ScrollView contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 40 }}
        refreshControl={<RefreshControl tintColor={C.accent} refreshing={false} onRefresh={q.reload} />}>
        <View style={st.head}>
          <Text style={st.title}>Live</Text>
          <Text style={st.updated}>
            {q.updated ? `Updated ${q.updated.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}` : ''}
            {on.length ? ` · every ${d.poll_seconds}s` : ''}
          </Text>
        </View>
        <CompSwitch />

        {d.error && !d.games.length && (
          <Card style={{ borderColor: C.amber }}>
            <Text style={st.warn}>Can't reach the live feed right now.</Text>
            <Sub>{d.backup ? d.error : `${d.error}. Add a free football-data.org key as FOOTBALL_DATA_KEY in backend/.env for a backup.`}</Sub>
          </Card>
        )}

        {!d.games.length && !d.error && (
          <Card style={{ alignItems: 'center', paddingVertical: 24, gap: 6 }}>
            <Text style={st.empty}>No {COMP_NAME[comp]} games today</Text>
            {d.next && (
              <Sub style={{ textAlign: 'center' }}>
                Next up: {d.next.home.name} v {d.next.away.name}, {kickoff(d.next.date, d.next.time)}
              </Sub>
            )}
            <Sub style={{ textAlign: 'center' }}>On match days you'll see scores, events, stats and the model's chances update here as the game goes.</Sub>
          </Card>
        )}

        {on.length > 0 && <Text style={st.section}>In play</Text>}
        {on.map((g) => <GameCard key={g.fixture_id} g={g} />)}
        {later.length > 0 && <Text style={st.section}>Later today</Text>}
        {later.map((g) => <GameCard key={g.fixture_id} g={g} />)}
        {done.length > 0 && <Text style={st.section}>Finished</Text>}
        {done.map((g) => <GameCard key={g.fixture_id} g={g} />)}

        {d.games.length > 0 && (
          <Sub style={{ textAlign: 'center' }}>
            Scores from {d.source === 'football-data' ? 'football-data.org' : 'ESPN'}. The chances re-run the model with the score, time left, red cards and shots on target.
          </Sub>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

function GameCard({ g }: { g: LiveGame }) {
  const f = g.fixture;
  const started = g.state !== 'pre';
  return (
    <Pressable onPress={() => router.push(started ? `/live/${encodeURIComponent(g.fixture_id)}` : `/match/${encodeURIComponent(g.fixture_id)}`)}>
      <Card style={[{ gap: 12 }, g.state === 'in' ? { borderColor: C.redSoft } : {}]}>
        <View style={st.row}>
          <Team name={f.home.name} short={f.home.short} colour={f.home.colour} reds={g.reds.home} />
          <View style={{ alignItems: 'center', gap: 6, minWidth: 96 }}>
            {started ? <Text style={st.score}>{g.score.home ?? 0} - {g.score.away ?? 0}</Text> : <Text style={st.vs}>v</Text>}
            <LiveTag g={g} />
          </View>
          <Team name={f.away.name} short={f.away.short} colour={f.away.colour} reds={g.reds.away} />
        </View>
        {started && (scorers(g.events, 'home') || scorers(g.events, 'away')) ? (
          <View style={st.row}>
            <Text style={[st.scorers, { textAlign: 'left' }]}>{scorers(g.events, 'home')}</Text>
            <Text style={[st.scorers, { textAlign: 'right' }]}>{scorers(g.events, 'away')}</Text>
          </View>
        ) : null}
        <ChanceShift pre={g.pre} now={g.now} homeShort={f.home.short} awayShort={f.away.short} homeColour={f.home.colour} awayColour={f.away.colour} />
        {g.next_goal && (
          <Text style={st.next}>
            Next goal: {f.home.short} {pct(g.next_goal.home)} · none {pct(g.next_goal.none)} · {f.away.short} {pct(g.next_goal.away)}
          </Text>
        )}
      </Card>
    </Pressable>
  );
}

function Team({ name, short, colour, reds }: { name: string; short: string; colour: string; reds: number }) {
  return (
    <View style={{ flex: 1, alignItems: 'center', gap: 6 }}>
      <Crest short={short} colour={colour} size={40} />
      <Text style={st.team} numberOfLines={1}>{name}</Text>
      {reds > 0 && <View style={st.reds}>{Array.from({ length: reds }).map((_, i) => <View key={i} style={st.redCard} />)}</View>}
    </View>
  );
}

const st = StyleSheet.create({
  head: { flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', paddingHorizontal: 4 },
  title: { fontSize: 28, fontWeight: '900', color: C.ink },
  updated: { fontSize: 12, color: C.sub },
  section: { fontSize: 13, fontWeight: '800', color: C.sub, letterSpacing: 0.6, textTransform: 'uppercase', marginTop: 4, paddingHorizontal: 4 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  team: { color: C.ink, fontWeight: '700', fontSize: 14 },
  score: { color: C.ink, fontWeight: '900', fontSize: 32, letterSpacing: 1 },
  vs: { color: C.sub, fontWeight: '800', fontSize: 20 },
  scorers: { flex: 1, color: C.sub, fontSize: 12 },
  next: { color: C.sub, fontSize: 12, textAlign: 'center' },
  reds: { flexDirection: 'row', gap: 3 },
  redCard: { width: 8, height: 11, borderRadius: 2, backgroundColor: C.red },
  warn: { color: C.amber, fontWeight: '800', marginBottom: 4 },
  empty: { color: C.ink, fontWeight: '800', fontSize: 17 },
});
