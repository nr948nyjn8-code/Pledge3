import { router } from 'expo-router';
import React from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { recText, TIER_COLOUR } from '@/components/rules';
import { Card, ErrorView, Loading, Sub } from '@/components/ui';
import { api, RuleDef } from '@/lib/api';
import { useApi } from '@/lib/useApi';
import { C, pct } from '@/lib/theme';

const SECTIONS: [string, string][] = [
  ['banker', 'Bankers (biggest stakes)'], ['rule', 'Filed rules'], ['star', '★ games'], ['warn', 'Keep off the slip'],
  ['weigh', 'Weigh, but not rules yet'], ['watch', 'Watch list'],
];

const MARKET_LABEL: Record<string, string> = {
  'total_4.5|under': 'Under 4.5', 'total_3.5|under': 'Under 3.5', 'total_1.5|over': 'Over 1.5', 'total_2.5|over': 'Over 2.5',
  'double_chance|draw_away': 'Away win or draw', 'btts|yes': 'Both teams to score', 'home_goals_0.5|over': 'Home side scores',
  '1x2|home': 'Home win',
};

export default function Rules() {
  const q = useApi(() => api.rules());
  if (q.loading && !q.data) return <Loading />;
  if (q.error || !q.data) return <ErrorView error={q.error ?? 'No data'} onRetry={q.reload} />;
  const d = q.data;
  return (
    <ScrollView contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 48 }}>
      <Sub>
        Each rule is a test on this season's numbers. "Past seasons" re-runs the same test on every Premier League game
        from {d.seasons}, using only the games played before each match, next to how often that bet lands in all games.
      </Sub>
      {SECTIONS.map(([tier, title]) => {
        const rs = d.rules.filter((r) => r.tier === tier);
        if (!rs.length) return null;
        return (
          <View key={tier} style={{ gap: 10 }}>
            <Text style={[st.section, { color: TIER_COLOUR[tier as RuleDef['tier']] }]}>{title}</Text>
            {rs.map((r) => <RuleCard key={r.id} r={r} />)}
          </View>
        );
      })}
      <Card style={{ gap: 6 }}>
        <Text style={st.title}>Schedule and momentum</Text>
        <Sub>
          Momentum (form weighed by who they played): a team that out-scored expectations by a goal a game over its last 6
          scored about {d.effects.momentum.att.toFixed(2)} more than expected next time ({d.effects.momentum.n.toLocaleString()} team-games).
          So it counts, but only a little.
        </Sub>
        <Sub>
          Rest between league games: {Object.entries(d.effects.rest).map(([k, v]) => `${k === 'short' ? '3 days or fewer' : k === 'normal' ? '4-5 days' : '6+ days'}: scored ${pct(v.att)} of expected (${v.n} games)`).join('; ')}.
          Short rest made no clear difference, so the nudge is tiny. Cup and European games are added from ESPN when your server can reach it.
        </Sub>
      </Card>
    </ScrollView>
  );
}

function RuleCard({ r }: { r: RuleDef }) {
  const col = TIER_COLOUR[r.tier];
  const picks = Object.entries(r.backtest.picks ?? {});
  const avoid = Object.entries(r.backtest.avoid ?? {});
  return (
    <Card style={{ gap: 8, borderLeftWidth: 3, borderLeftColor: col }}>
      <Text style={st.title}>{r.title}</Text>
      {!!r.desc && <Text style={st.desc}>{r.desc}</Text>}
      <Text style={st.test}>Test: {r.test}</Text>
      <View style={st.recs}>
        <Text style={st.rec}>Your record: <Text style={st.recVal}>{r.your_record ?? '–'}</Text></Text>
        {r.backtest.fired != null && <Text style={st.rec}>Fired in past seasons: <Text style={st.recVal}>{r.backtest.fired}</Text></Text>}
      </View>
      {picks.map(([k, v]) => (
        <Text key={k} style={st.line}>
          ✓ {MARKET_LABEL[k] ?? k}: {recText(v)} <Text style={st.base}>v {pct(r.baseline[k])} in all games</Text>{' '}
          <Text style={{ color: (v.rate ?? 0) - (r.baseline[k] ?? 0) >= 0.03 ? C.green : (v.rate ?? 0) - (r.baseline[k] ?? 0) <= -0.03 ? C.red : C.sub, fontWeight: '800' }}>
            ({(((v.rate ?? 0) - (r.baseline[k] ?? 0)) * 100).toFixed(0)} pts)
          </Text>
        </Text>
      ))}
      {avoid.map(([k, v]) => (
        <Text key={k} style={[st.line, { color: C.red }]}>
          ✕ Leave off {MARKET_LABEL[k] ?? k}: landed {recText(v)} <Text style={st.base}>v {pct(r.baseline[k])} in all games</Text>
        </Text>
      ))}
      {r.upcoming.length > 0 && (
        <View style={{ gap: 4, marginTop: 4 }}>
          <Text style={st.rec}>Fires on:</Text>
          {r.upcoming.map((u, i) => (
            <Pressable key={i} onPress={() => router.push(`/match/${encodeURIComponent(u.fixture.id)}`)}>
              <Text style={st.fix}>{u.fixture.home.short} v {u.fixture.away.short} · {u.fixture.date.slice(5)} →</Text>
            </Pressable>
          ))}
        </View>
      )}
    </Card>
  );
}

const st = StyleSheet.create({
  section: { fontSize: 13, fontWeight: '900', letterSpacing: 0.6, textTransform: 'uppercase', marginTop: 6 },
  title: { color: C.ink, fontWeight: '800', fontSize: 16 },
  desc: { color: C.ink, fontSize: 14 },
  test: { color: C.sub, fontSize: 12.5, lineHeight: 18 },
  recs: { flexDirection: 'row', flexWrap: 'wrap', gap: 14 },
  rec: { color: C.sub, fontSize: 12.5 },
  recVal: { color: C.ink, fontWeight: '800' },
  line: { color: C.ink, fontSize: 13 },
  base: { color: C.sub },
  fix: { color: C.accent, fontWeight: '700', fontSize: 13 },
});
