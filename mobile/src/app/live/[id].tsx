import { router, Stack, useLocalSearchParams } from 'expo-router';
import React, { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { ChanceShift, LiveTag, StatBars, Timeline } from '@/components/live';
import { Card, Crest, ErrorView, H, Loading, Segmented, Sub } from '@/components/ui';
import { api, LiveDetail } from '@/lib/api';
import { usePoll } from '@/lib/usePoll';
import { C, pct, probColour } from '@/lib/theme';

type Tab = 'chances' | 'stats' | 'events' | 'lineups';

export default function LiveMatch() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const q = usePoll(() => api.liveMatch(id), [id]);
  const [tab, setTab] = useState<Tab>('chances');
  if (q.loading && !q.data) return <Loading />;
  if (q.error && !q.data) return <ErrorView error={q.error} onRetry={q.reload} />;
  const g = q.data!;
  const f = g.fixture;

  return (
    <>
      <Stack.Screen options={{ title: `${f.home.short} v ${f.away.short} · Live` }} />
      <ScrollView contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 48 }}>
        <Card style={{ gap: 14 }}>
          <View style={st.row}>
            <View style={st.side}><Crest short={f.home.short} colour={f.home.colour} size={44} /><Text style={st.team}>{f.home.name}</Text></View>
            <View style={{ alignItems: 'center', gap: 6 }}>
              <Text style={st.score}>{g.score.home ?? 0} - {g.score.away ?? 0}</Text>
              <LiveTag g={g} />
              {g.ht && g.state !== 'ht' && <Text style={st.ht}>HT {g.ht.home}-{g.ht.away}</Text>}
            </View>
            <View style={st.side}><Crest short={f.away.short} colour={f.away.colour} size={44} /><Text style={st.team}>{f.away.name}</Text></View>
          </View>
          <ChanceShift pre={g.pre} now={g.now} homeShort={f.home.short} awayShort={f.away.short} homeColour={f.home.colour} awayColour={f.away.colour} />
          {g.next_goal && (
            <View style={st.nextRow}>
              <NextGoal label={`${f.home.short} next`} p={g.next_goal.home} />
              <NextGoal label="No more goals" p={g.next_goal.none} />
              <NextGoal label={`${f.away.short} next`} p={g.next_goal.away} />
            </View>
          )}
        </Card>

        <Card style={{ gap: 8 }}>
          <H>Why the chances moved</H>
          {g.reasons.map((r, i) => <Text key={i} style={st.reason}>• {r}</Text>)}
        </Card>

        <Segmented value={tab} onChange={setTab} options={[
          { key: 'chances', label: 'Chances' }, { key: 'stats', label: 'Stats' },
          { key: 'events', label: 'Events' }, { key: 'lineups', label: 'Line-ups' },
        ]} />

        {tab === 'chances' && <Chances g={g} />}
        {tab === 'stats' && <Card><StatBars home={g.stats.home} away={g.stats.away} homeColour={f.home.colour} awayColour={f.away.colour} /></Card>}
        {tab === 'events' && <Card><Timeline events={g.events_all} /></Card>}
        {tab === 'lineups' && <Lineups g={g} />}

        <Pressable onPress={() => router.push(`/match/${encodeURIComponent(g.fixture_id)}`)}>
          <Text style={st.link}>Pre-match preview and bets →</Text>
        </Pressable>
        <Sub style={{ textAlign: 'center' }}>
          {q.updated ? `Updated ${q.updated.toLocaleTimeString('en-GB')}` : ''} · source {g.source === 'espn' ? 'ESPN' : 'football-data.org'}.
          Live chances are the model's view, not bookmaker in-play prices.
        </Sub>
      </ScrollView>
    </>
  );
}

function NextGoal({ label, p }: { label: string; p: number }) {
  return (
    <View style={st.ng}>
      <Text style={st.ngP}>{pct(p)}</Text>
      <Text style={st.ngLabel}>{label}</Text>
    </View>
  );
}

function Chances({ g }: { g: LiveDetail }) {
  return (
    <View style={{ gap: 10 }}>
      {g.markets.map((m) => (
        <Card key={m.key} style={{ gap: 8, padding: 12 }}>
          <Text style={st.mName}>{m.name}{m.key.startsWith('total_') ? ` ${m.key.split('_')[1]}` : ''}</Text>
          {m.selections.map((s) => (
            <View key={s.selection} style={st.selRow}>
              <Text style={st.selLabel} numberOfLines={1}>{s.label}</Text>
              {s.result ? (
                <Text style={[st.badge, { color: s.result === 'won' ? C.green : C.red, borderColor: s.result === 'won' ? C.green : C.red }]}>
                  {s.result === 'won' ? 'LANDED' : 'LOST'}
                </Text>
              ) : (
                <>
                  <Text style={st.pre}>{pct(s.pre)}</Text>
                  <Text style={st.arrow}>→</Text>
                  <Text style={[st.now, { color: probColour(s.now) }]}>{pct(s.now)}</Text>
                </>
              )}
            </View>
          ))}
        </Card>
      ))}
      <Sub>Left: the model before kick-off. Right: now. "Landed" means it can't lose from here.</Sub>
    </View>
  );
}

function Lineups({ g }: { g: LiveDetail }) {
  const sides = (['home', 'away'] as const).filter((s) => g.lineups[s]);
  if (!sides.length) return <Card><Sub>Line-ups aren't in the feed for this game.</Sub></Card>;
  return (
    <View style={{ flexDirection: 'row', gap: 10 }}>
      {sides.map((s) => {
        const l = g.lineups[s]!;
        return (
          <Card key={s} style={{ flex: 1, gap: 4, padding: 12 }}>
            <Text style={st.mName}>{g.fixture[s].short}{l.formation ? ` · ${l.formation}` : ''}</Text>
            {l.starters.map((p, i) => <Text key={i} style={st.player} numberOfLines={1}>{p.number ? `${p.number}  ` : ''}{p.name}</Text>)}
          </Card>
        );
      })}
    </View>
  );
}

const st = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  side: { flex: 1, alignItems: 'center', gap: 6 },
  team: { color: C.ink, fontWeight: '700', fontSize: 14, textAlign: 'center' },
  score: { color: C.ink, fontWeight: '900', fontSize: 40, letterSpacing: 1 },
  ht: { color: C.sub, fontSize: 12 },
  nextRow: { flexDirection: 'row', gap: 8 },
  ng: { flex: 1, backgroundColor: C.card2, borderRadius: 12, paddingVertical: 10, alignItems: 'center', gap: 2 },
  ngP: { color: C.ink, fontWeight: '800', fontSize: 16 },
  ngLabel: { color: C.sub, fontSize: 10.5, fontWeight: '700' },
  reason: { color: C.ink, fontSize: 14, lineHeight: 20 },
  mName: { color: C.ink, fontWeight: '800', fontSize: 15 },
  selRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  selLabel: { flex: 1, color: C.sub, fontSize: 13.5 },
  pre: { color: C.faint, fontSize: 13, width: 40, textAlign: 'right' },
  arrow: { color: C.faint },
  now: { fontWeight: '800', fontSize: 15, width: 44, textAlign: 'right' },
  badge: { fontSize: 11, fontWeight: '900', borderWidth: 1, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2, letterSpacing: 0.5 },
  player: { color: C.ink, fontSize: 13 },
  link: { color: C.accent, fontWeight: '700', textAlign: 'center', paddingVertical: 6 },
});
