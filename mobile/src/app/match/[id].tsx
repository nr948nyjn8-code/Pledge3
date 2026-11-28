import { router, Stack, useLocalSearchParams } from 'expo-router';
import React, { useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { BetCard } from '@/components/BetCard';
import { FormChart } from '@/components/FormChart';
import { Card, Crest, ErrorView, FormDots, H, InsightList, Loading, Pill, ProbBar, Segmented, Sub } from '@/components/ui';
import { LiveTag } from '@/components/live';
import { RuleBlock, RulesLink } from '@/components/rules';
import { NewsTab } from '@/components/news';
import { api, Bucket, LiveDetail, MatchDetail, MatchSide, ParForm, PhaseSplit, Rec } from '@/lib/api';
import { useApi } from '@/lib/useApi';
import { C, kickoff, pct } from '@/lib/theme';

type Tab = 'why' | 'news' | 'bets' | 'form' | 'patterns' | 'h2h';

export default function MatchScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const q = useApi(() => api.match(id), [id]);
  const [tab, setTab] = useState<Tab>('why');

  if (q.loading && !q.data) return <Loading />;
  if (q.error || !q.data) return <ErrorView error={q.error ?? 'Not found'} onRetry={q.reload} />;
  const m = q.data;

  return (
    <>
      <Stack.Screen options={{ title: `${m.home.short} v ${m.away.short}` }} />
      <ScrollView contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 48 }}>
        <LiveBanner id={m.fixture.id} />
        <Header m={m} />
        <Segmented
          value={tab}
          onChange={setTab}
          options={[
            { key: 'why', label: 'Why' },
            { key: 'news', label: m.news?.flags?.some((f) => f.level !== 'small') ? 'News !' : 'News' },
            { key: 'bets', label: 'Bets' },
            { key: 'form', label: 'Form' },
            { key: 'patterns', label: 'Patterns' },
            { key: 'h2h', label: 'H2H' },
          ]}
        />
        {tab === 'why' && <Why m={m} />}
        {tab === 'news' && <NewsTab m={m} />}
        {tab === 'bets' && <Bets id={m.fixture.id} />}
        {tab === 'form' && <Form m={m} />}
        {tab === 'patterns' && <Patterns m={m} />}
        {tab === 'h2h' && <H2H m={m} />}
      </ScrollView>
    </>
  );
}

/** Shows the score and a link to the live view when this game is on (or just finished) today. */
function LiveBanner({ id }: { id: string }) {
  const [g, setG] = useState<LiveDetail | null>(null);
  useEffect(() => {
    if (!id.startsWith(new Date().toISOString().slice(0, 10)) && !isToday(id)) return;
    api.liveMatch(id).then(setG).catch(() => {});
  }, [id]);
  if (!g || g.state === 'pre' || g.state === 'off') return null;
  return (
    <Pressable onPress={() => router.push(`/live/${encodeURIComponent(id)}`)} style={st.liveBanner}>
      <LiveTag g={g} />
      <Text style={st.liveScore}>{g.fixture.home.short} {g.score.home ?? 0} - {g.score.away ?? 0} {g.fixture.away.short}</Text>
      <Text style={st.liveLink}>Live view →</Text>
    </Pressable>
  );
}

const isToday = (id: string) => {
  const d = new Date();
  const local = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  return id.startsWith(local);
};

function Header({ m }: { m: MatchDetail }) {
  const p = m.markets.find((x) => x.key === '1x2')!.selections;
  return (
    <Card>
      <View style={st.headRow}>
        <TeamHead side={m.home} />
        <View style={{ alignItems: 'center' }}>
          <Text style={st.kick}>{m.fixture.time || 'TBC'}</Text>
          <Text style={st.date}>{kickoff(m.fixture.date)}</Text>
        </View>
        <TeamHead side={m.away} />
      </View>
      <View style={st.xgRow}>
        <Text style={st.xgNum}>{m.xg.home.toFixed(2)}</Text>
        <Text style={st.xgLabel}>expected goals</Text>
        <Text style={st.xgNum}>{m.xg.away.toFixed(2)}</Text>
      </View>
      {m.news?.adjust.applied && (m.news.adjust.xg_stats.home !== m.xg.home || m.news.adjust.xg_stats.away !== m.xg.away) && (
        <Text style={st.date}>Includes team news (stats alone: {m.news.adjust.xg_stats.home.toFixed(2)} - {m.news.adjust.xg_stats.away.toFixed(2)})</Text>
      )}
      <ProbBar home={p[0].model_prob} draw={p[1].model_prob} away={p[2].model_prob} homeColour={m.home.colour} awayColour={m.away.colour} />
    </Card>
  );
}

function TeamHead({ side }: { side: MatchSide }) {
  return (
    <Pressable onPress={() => router.push(`/team/${encodeURIComponent(side.name)}`)} style={{ alignItems: 'center', flex: 1 }}>
      <Crest short={side.short} colour={side.colour} size={50} />
      <Text style={st.teamName} numberOfLines={1}>{side.name}</Text>
      <Text style={st.tier}>{side.style} · {side.tier}</Text>
    </Pressable>
  );
}

function Why({ m }: { m: MatchDetail }) {
  const leanCol = (l: string) => (l === 'home' ? m.home.colour : l === 'away' ? m.away.colour : C.faint);
  const leanName = (l: string) => (l === 'home' ? m.home.short : l === 'away' ? m.away.short : 'even');
  return (
    <>
      <Card style={{ borderColor: C.accentLine }}>
        <H>The model's view</H>
        <Text style={st.summary}>{m.explain.summary}</Text>
      </Card>
      <Card style={{ gap: 16 }}>
        <H>Your rules</H>
        {m.rules.length ? (
          m.rules.map((r) => <RuleBlock key={r.id} r={r} fixtureId={m.fixture.id} match={`${m.home.name} v ${m.away.name}`} />)
        ) : (
          <Sub>None of your rules fire on this game{m.checks.table.played.home < 5 || m.checks.table.played.away < 5 ? ' (they need 5+ league games each this season)' : ''}.</Sub>
        )}
        <RulesLink />
      </Card>
      <Checks m={m} />
      <Card>
        <H>What drives it</H>
        <View style={{ gap: 14 }}>
          {m.explain.factors.map((f) => (
            <View key={f.label} style={{ flexDirection: 'row', gap: 12 }}>
              <View style={[st.leanBar, { backgroundColor: leanCol(f.lean) }]} />
              <View style={{ flex: 1 }}>
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                  <Text style={st.factor}>{f.label}</Text>
                  <Text style={[st.lean, { color: f.lean === 'neutral' ? C.sub : C.ink }]}>favours {leanName(f.lean)}</Text>
                </View>
                <Text style={st.factorText}>{f.text}</Text>
              </View>
            </View>
          ))}
        </View>
        {m.explain.cautions.map((c) => <Sub key={c} style={{ marginTop: 10, color: C.amber }}>⚠ {c}</Sub>)}
      </Card>
      <Card>
        <H>Insights</H>
        <InsightList items={m.insights.home} colour={m.home.colour} />
        <View style={{ height: 8 }} />
        <InsightList items={m.insights.away} colour={m.away.colour} />
        {!m.insights.home.length && !m.insights.away.length && <Sub>No standout trends right now.</Sub>}
      </Card>
      <Card>
        <H>Most likely scores</H>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {Object.entries(m.correct_score).map(([score, p]) => (
            <View key={score} style={st.score}>
              <Text style={st.scoreText}>{score}</Text>
              <Text style={st.scoreP}>{pct(p, 1)}</Text>
            </View>
          ))}
        </View>
      </Card>
    </>
  );
}

function Checks({ m }: { m: MatchDetail }) {
  const c = m.checks;
  const H_ = m.home.short, A_ = m.away.short;
  const line = (r: Rec) => (r.p ? `P${r.p} W${r.w} D${r.d} L${r.l} · ${r.gf}-${r.ga} · ${r.avg_total} goals a game · BTTS ${pct(r.btts)}` : 'No games yet');
  return (
    <Card style={{ gap: 14 }}>
      <H>Checks (this season only)</H>
      <View style={{ gap: 6 }}>
        <Text style={st.factor}>Similar opponents</Text>
        <Text style={st.factorText}><Text style={st.bold}>{H_}</Text> v other {c.similar.home.band} sides: {line(c.similar.home)}</Text>
        <Text style={st.factorText}><Text style={st.bold}>{A_}</Text> v other {c.similar.away.band} sides: {line(c.similar.away)}</Text>
      </View>
      <View style={{ gap: 6 }}>
        <Text style={st.factor}>Form weighed by who they played (last 6)</Text>
        <ParRow f={c.form.home} name={H_} />
        <ParRow f={c.form.away} name={A_} />
      </View>
      <View style={{ gap: 6 }}>
        <Text style={st.factor}>Home and away</Text>
        <Text style={st.factorText}><Text style={st.bold}>{H_}</Text> at home ({c.table.home ? `${c.table.home} in table` : ''}): {line(c.venue.home)}</Text>
        <Text style={st.factorText}><Text style={st.bold}>{A_}</Text> away ({c.table.away ? `${c.table.away} in table` : ''}): {line(c.venue.away)}</Text>
      </View>
      <View style={{ gap: 6 }}>
        <Text style={st.factor}>Rest and schedule</Text>
        {(['home', 'away'] as const).map((s) => {
          const r = c.schedule[s].rest;
          const name = s === 'home' ? H_ : A_;
          if (!r || r.days == null || r.days > 30) return <Text key={s} style={st.factorText}><Text style={st.bold}>{name}</Text>: no recent games on record.</Text>;
          return (
            <Text key={s} style={st.factorText}>
              <Text style={st.bold}>{name}</Text>: {r.days} days since {r.last_comp}{r.games_8d >= 2 ? `, ${r.games_8d} games in 8 days` : ''}
              {r.next_extra && r.next_extra.days <= 5 ? `, ${r.next_extra.comp} in ${r.next_extra.days} days` : ''}
              {c.schedule[s].notes.length ? ` (${c.schedule[s].notes.join(', ')})` : ''}
            </Text>
          );
        })}
      </View>
    </Card>
  );
}

function ParRow({ f, name }: { f: ParForm; name: string }) {
  const t = f.total;
  if (!t.n) return <Text style={st.factorText}><Text style={st.bold}>{name}</Text>: no games yet.</Text>;
  const d = t.pts_diff;
  return (
    <View style={{ gap: 4 }}>
      <Text style={st.factorText}>
        <Text style={st.bold}>{name}</Text> {t.pts} pts from {t.n} v {t.exp_pts.toFixed(1)} expected{' '}
        <Text style={{ color: d > 0.5 ? C.green : d < -0.5 ? C.red : C.sub, fontWeight: '800' }}>({d > 0 ? '+' : ''}{d.toFixed(1)})</Text>
        {t.avg_opp_pos ? ` · opponents' average place ${t.avg_opp_pos}` : ''}
      </Text>
      <View style={{ flexDirection: 'row', gap: 4, flexWrap: 'wrap' }}>
        {f.games.map((g, i) => {
          const col = g.gf > g.ga ? C.green : g.gf === g.ga ? C.faint : C.red;
          return (
            <View key={i} style={[st.parPill, { borderColor: col }]}>
              <Text style={[st.parText, { color: col }]}>{g.gf}-{g.ga}</Text>
              <Text style={st.parOpp}>{g.venue === 'H' ? 'v' : '@'} {g.opp_short ?? g.opp.slice(0, 3).toUpperCase()}{g.opp_pos ? ` (${g.opp_pos})` : ''}</Text>
            </View>
          );
        })}
      </View>
    </View>
  );
}

function Bets({ id }: { id: string }) {
  const q = useApi(() => api.cards({ fixtures: [id], sort: 'kickoff', days: 60 }), [id]);
  if (q.loading && !q.data) return <Loading />;
  if (q.error || !q.data) return <ErrorView error={q.error ?? 'No data'} onRetry={q.reload} />;
  return (
    <>
      {q.data.cards.map((c) => <BetCard key={`${c.id}|${c.default}`} card={c} showFixture={false} />)}
      <Card>
        <H>Player bets</H>
        <Sub>Goalscorer, shots and cards markets need a player-stats feed (API-Football or Sportmonks), planned next.</Sub>
      </Card>
    </>
  );
}

function Form({ m }: { m: MatchDetail }) {
  const [side, setSide] = useState<'home' | 'away'>('home');
  const team = side === 'home' ? m.home : m.away;
  const rows = side === 'home' ? m.recent.home : m.recent.away;
  return (
    <>
      <Segmented options={[{ key: 'home', label: m.home.name }, { key: 'away', label: m.away.name }]} value={side} onChange={setSide} />
      <Card>
        <H>Trend analysis</H>
        <FormChart rows={rows} team={team.name} />
      </Card>
      <Card>
        <H right={<FormDots results={rows.slice(-6).map((r) => r.result)} />}>Recent results</H>
        {rows.slice().reverse().map((r) => (
          <View key={r.date + r.opponent} style={st.resRow}>
            <Text style={st.resDate}>{r.date.slice(2)}</Text>
            <Text style={st.resOpp} numberOfLines={1}>{r.venue === 'H' ? 'vs' : '@'} {r.opponent}</Text>
            <Text style={[st.resScore, { color: r.result === 'W' ? C.green : r.result === 'L' ? C.red : C.sub }]}>{r.gf}–{r.ga}</Text>
          </View>
        ))}
      </Card>
    </>
  );
}

function BucketCard({ b, league }: { b: Bucket; league: Record<string, number> }) {
  if (!b.n) return null;
  const rows: [string, number | undefined, number][] = [
    ['Home win', b.home_win, league.home_win],
    ['Draw', b.draw, league.draw],
    ['Away win', b.away_win, league.away_win],
    ['Both score', b.btts, league.btts],
    ['Over 2.5', b.over25, league.over25],
  ];
  return (
    <Card>
      <Text style={st.bucketTitle}>{b.title}</Text>
      <Sub style={{ marginBottom: 8 }}>{b.n} matches since 2019/20 · {b.avg_goals} goals a game (league {league.goals.toFixed(2)})</Sub>
      {rows.map(([label, v, base]) => {
        const diff = ((v ?? 0) - base) * 100;
        return (
          <View key={label} style={st.bRow}>
            <Text style={st.bLabel}>{label}</Text>
            <View style={st.bTrack}>
              <View style={[st.bFill, { width: `${(v ?? 0) * 100}%` }]} />
              <View style={[st.bBase, { left: `${base * 100}%` }]} />
            </View>
            <Text style={st.bVal}>{pct(v)}</Text>
            <Text style={[st.bDiff, { color: Math.abs(diff) < 3 ? C.faint : diff > 0 ? C.green : C.red }]}>{diff >= 0 ? '+' : ''}{diff.toFixed(0)}</Text>
          </View>
        );
      })}
    </Card>
  );
}

function PhaseCard({ m }: { m: MatchDetail }) {
  const row = (name: string, p: PhaseSplit) =>
    p.n ? (
      <View style={st.phaseRow} key={name}>
        <Text style={st.phaseTeam}>{name}</Text>
        <Text style={st.phaseCell}>{p.points?.toFixed(2)}<Text style={st.phaseSmall}> /{p.season_points?.toFixed(2)}</Text></Text>
        <Text style={st.phaseCell}>{p.goals_for?.toFixed(2)}<Text style={st.phaseSmall}> /{p.season_goals_for?.toFixed(2)}</Text></Text>
        <Text style={st.phaseCell}>{p.goals_against?.toFixed(2)}<Text style={st.phaseSmall}> /{p.season_goals_against?.toFixed(2)}</Text></Text>
      </View>
    ) : (
      <Sub key={name}>{name}: not enough matches in this phase.</Sub>
    );
  return (
    <Card>
      <H>{m.patterns.phase.label}</H>
      <Sub style={{ marginBottom: 8 }}>Per game in this phase over the last three seasons, against their overall average.</Sub>
      <View style={st.phaseRow}>
        <Text style={st.phaseTeam} />
        <Text style={st.phaseHead}>Pts</Text>
        <Text style={st.phaseHead}>Scored</Text>
        <Text style={st.phaseHead}>Conceded</Text>
      </View>
      {row(m.home.name, m.patterns.phase_home)}
      {row(m.away.name, m.patterns.phase_away)}
    </Card>
  );
}

function Patterns({ m }: { m: MatchDetail }) {
  const nudge = (x: number) => `${x >= 1 ? '+' : ''}${((x - 1) * 100).toFixed(0)}%`;
  return (
    <>
      <Card>
        <H>How the model adjusts</H>
        <Sub>
          {m.home.name} expected goals {nudge(m.patterns.adj_home)} and {m.away.name} {nudge(m.patterns.adj_away)} from the style-vs-tier patterns below. {m.patterns.patterns_note}
        </Sub>
      </Card>
      {m.patterns.patterns.map((b) => <BucketCard key={b.id} b={b} league={m.patterns.league} />)}
      {!m.patterns.patterns.length && <Sub>Not enough style data for a promoted side yet.</Sub>}
      <PhaseCard m={m} />
      <Sub>Bars show the rate for this matchup type; the white tick is the league average.</Sub>
    </>
  );
}

function H2H({ m }: { m: MatchDetail }) {
  if (!m.h2h.length) return <Card><Sub>These sides haven't met in the Premier League since 2019/20.</Sub></Card>;
  return (
    <Card>
      <H>Last {m.h2h.length} meetings</H>
      {m.h2h.slice().reverse().map((g) => (
        <View key={g.date} style={st.resRow}>
          <Text style={st.resDate}>{g.date.slice(0, 7)}</Text>
          <Text style={st.resOpp} numberOfLines={1}>{g.home} v {g.away}</Text>
          <Text style={st.resScore}>{g.hg}–{g.ag}</Text>
        </View>
      ))}
    </Card>
  );
}

const st = StyleSheet.create({
  bold: { color: C.ink, fontWeight: '800' },
  parPill: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 6, paddingVertical: 3, alignItems: 'center' },
  parText: { fontSize: 12, fontWeight: '900' },
  parOpp: { fontSize: 10, color: C.sub },
  liveBanner: { flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: C.card, borderWidth: 1, borderColor: C.red, borderRadius: 16, padding: 12 },
  liveScore: { flex: 1, color: C.ink, fontWeight: '900', fontSize: 16 },
  liveLink: { color: C.accent, fontWeight: '700' },
  headRow: { flexDirection: 'row', alignItems: 'center' },
  teamName: { fontSize: 15, fontWeight: '800', color: C.ink, marginTop: 8 },
  tier: { fontSize: 11, color: C.sub, marginTop: 2, textAlign: 'center' },
  kick: { fontSize: 22, fontWeight: '900', color: C.ink },
  date: { fontSize: 12, color: C.sub, marginTop: 2 },
  xgRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginVertical: 14 },
  xgNum: { fontSize: 24, fontWeight: '900', color: C.ink },
  xgLabel: { fontSize: 12, color: C.sub },
  summary: { fontSize: 15, color: C.ink, lineHeight: 22 },
  leanBar: { width: 4, borderRadius: 2 },
  factor: { fontSize: 14, fontWeight: '800', color: C.ink },
  lean: { fontSize: 11, fontWeight: '700' },
  factorText: { fontSize: 13.5, color: C.sub, lineHeight: 19, marginTop: 3 },
  score: { backgroundColor: C.card2, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 8, alignItems: 'center', minWidth: 70 },
  scoreText: { fontSize: 16, fontWeight: '800', color: C.ink },
  scoreP: { fontSize: 11, color: C.sub },
  resRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 8, borderBottomWidth: 1, borderColor: C.line },
  resDate: { width: 70, fontSize: 12, color: C.sub },
  resOpp: { flex: 1, fontSize: 14, color: C.ink },
  resScore: { fontSize: 14, fontWeight: '800', color: C.ink, width: 44, textAlign: 'right' },
  bucketTitle: { fontSize: 15, fontWeight: '800', color: C.ink },
  bRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginVertical: 5 },
  bLabel: { width: 80, fontSize: 13, color: C.ink },
  bTrack: { flex: 1, height: 8, backgroundColor: C.card2, borderRadius: 4 },
  bFill: { height: 8, backgroundColor: C.accent, borderRadius: 4 },
  bBase: { position: 'absolute', top: -3, width: 2, height: 14, backgroundColor: C.ink },
  bVal: { width: 38, fontSize: 12, fontWeight: '700', color: C.ink, textAlign: 'right' },
  bDiff: { width: 30, fontSize: 12, fontWeight: '700', textAlign: 'right' },
  phaseRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 6 },
  phaseTeam: { flex: 1.3, fontSize: 13, fontWeight: '700', color: C.ink },
  phaseHead: { flex: 1, fontSize: 11, color: C.sub, fontWeight: '700' },
  phaseCell: { flex: 1, fontSize: 13, fontWeight: '700', color: C.ink },
  phaseSmall: { fontSize: 10, color: C.faint, fontWeight: '400' },
});
