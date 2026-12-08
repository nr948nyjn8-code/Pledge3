import { router } from 'expo-router';
import { OddsToggle, useOddsFormat } from '@/lib/oddsFormat';
import React, { useEffect, useState } from 'react';
import { syncDiary } from '@/lib/diary';
import { droppedFamilies, usePlan } from '@/lib/plan';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { OddsSlider } from '@/components/OddsSlider';
import { Button, Crest, ErrorView, Loading, RoundBtn, SectionTitle, Sub } from '@/components/ui';
import { TIER_COLOUR } from '@/components/rules';
import { api, RulesPage } from '@/lib/api';
import { COMP_NAME, CompSwitch, useComp } from '@/lib/competition';
import { legKey, useSlip } from '@/lib/slip';
import { useApi } from '@/lib/useApi';
import { C, odds } from '@/lib/theme';

const GROUPS = [
  { key: 'Result', label: 'Match result' },
  { key: 'Goals', label: 'Goals' },
  { key: 'Team goals', label: 'Team goals' },
  { key: 'Defence', label: 'Clean sheets' },
];

const KINDS: { key: 'value' | 'banker' | 'rules' | 'safe'; label: string; hint: string }[] = [
  { key: 'value', label: 'Best value', hint: 'The bets our model rates best for the price.' },
  { key: 'banker', label: 'Bankers', hint: 'Only your bankers: under 4.5 in both-need-it games, and Rule 4.' },
  { key: 'rules', label: 'My rules', hint: 'Only bets one of your rules backs.' },
  { key: 'safe', label: 'Safe', hint: 'Only bets the model gives a 70% or better chance.' },
];
const MARKETS = [
  { key: 'Result', label: 'Result' },
  { key: 'Goals', label: 'Goals' },
  { key: 'Team goals', label: 'Team goals' },
  { key: 'Defence', label: 'Clean sheets' },
];

export default function Home() {
  useOddsFormat();
  const { comp } = useComp();
  useEffect(() => { syncDiary().catch(() => {}); }, []); // log this week's suggestions, settle finished ones
  const fx = useApi(() => api.fixtures(10));
  const status = useApi(() => api.status());
  const slip = useSlip();
  const [target, setTarget] = useState(5);
  const [legs, setLegs] = useState(3);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  // Auto-build options
  const [kind, setKind] = useState<'value' | 'banker' | 'rules' | 'safe'>('value');
  const [groups, setGroups] = useState<string[]>([]);
  const rules = useApi(() => api.rules());
  const [plan] = usePlan();

  const build = async () => {
    setBusy(true);
    setErr(null);
    try {
      const r = await api.auto({
        target_odds: target, legs, groups, drop_families: droppedFamilies(plan),
        rules_only: kind === 'rules', tiers: kind === 'banker' ? ['banker'] : [], min_prob: kind === 'safe' ? 0.7 : 0,
      });
      slip.addMany(
        r.legs.map((l) => ({
          key: legKey(l.fixture_id, l.market, l.selection), fixture_id: l.fixture_id, market: l.market,
          selection: l.selection, label: l.label, market_name: l.market_name, match: l.match, bookmaker: null,
        })),
      );
      router.push({ pathname: '/slips', params: { built: String(Date.now()) } });
    } catch (e: any) {
      setErr(e?.message ?? 'Could not build a slip');
    } finally {
      setBusy(false);
    }
  };

  if (fx.loading && !fx.data) return <Loading />;
  if (fx.error) return <ErrorView error={fx.error} onRetry={fx.reload} />;
  const st_ = status.data;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg }} edges={['top']}>
      <ScrollView
        contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 }}
        refreshControl={<RefreshControl tintColor={C.accent} refreshing={fx.loading} onRefresh={() => { fx.reload(); status.reload(); }} />}
      >
        <View style={st.brandRow}>
          <Text style={st.brand}>PL<Text style={{ color: C.accent }}>Edge</Text></Text>
          {st_ && (
            <View style={[st.badge, st_.live_odds ? { borderColor: C.accentLine } : null]}>
              <View style={[st.dot, { backgroundColor: st_.live_odds ? C.green : C.amber }]} />
              <Text style={st.badgeText}>{comp === 'UCL' ? 'No odds' : st_.live_odds ? 'Live odds' : 'Demo odds'}</Text>
            </View>
          )}
        </View>
        <CompSwitch />
        <Pressable style={st.howCard} onPress={() => router.push('/how')}>
          <Text style={st.howIcon}>?</Text>
          <View style={{ flex: 1 }}>
            <Text style={st.howTitle}>New here? See how it works</Text>
            <Text style={st.howSub}>One minute, plain English</Text>
          </View>
          <Text style={st.howArrow}>→</Text>
        </Pressable>
        <OddsToggle />

        <View style={st.panel}>
          <Text style={st.panelTitle}>Set slip odds</Text>
          <View style={st.oddsRow}>
            <View style={{ flex: 1 }}>
              <OddsSlider value={target} onChange={setTarget} />
            </View>
            <Text style={st.target}>{target.toFixed(target % 1 ? 1 : 0)}x</Text>
          </View>
          <View style={st.buildRow}>
            <Button title={busy ? 'Building…' : 'Build slip'} onPress={build} disabled={busy} style={{ flex: 1 }} />
            <View style={st.legsBox}><Text style={st.legsText}>{legs} {legs === 1 ? 'leg' : 'legs'}</Text></View>
            <RoundBtn label="−" size={48} disabled={legs <= 1} onPress={() => setLegs(legs - 1)} />
            <RoundBtn label="+" size={48} disabled={legs >= 8} onPress={() => setLegs(legs + 1)} />
          </View>
          <Text style={st.optLabel}>What kind of slip?</Text>
          <View style={st.optRow}>
            {KINDS.map((k) => (
              <Pressable key={k.key} onPress={() => setKind(k.key)} style={[st.opt, kind === k.key && st.optOn]}>
                <Text style={[st.optText, kind === k.key && st.optTextOn]}>{k.label}</Text>
              </Pressable>
            ))}
          </View>
          <Text style={st.optHint}>{KINDS.find((k) => k.key === kind)?.hint}</Text>
          <Text style={st.optLabel}>Which bets? <Text style={st.optHint}>(none ticked = all)</Text></Text>
          <View style={st.optRow}>
            {MARKETS.map((m) => {
              const on = groups.includes(m.key);
              return (
                <Pressable key={m.key} onPress={() => setGroups(on ? groups.filter((g) => g !== m.key) : [...groups, m.key])} style={[st.opt, on && st.optOn]}>
                  <Text style={[st.optText, on && st.optTextOn]}>{m.label}</Text>
                </Pressable>
              );
            })}
          </View>
          {err && <Text style={st.err}>{err}</Text>}
          <Sub style={{ textAlign: 'center', marginTop: 10 }}>
            One bet per game, each priced near {odds(target ** (1 / legs))}. Coin flips and anything a rule says to leave off stay out.
            {kind === 'banker' ? ' Bankers are short prices, so the total may come in under your target.' : ''}
          </Sub>
        </View>

        <Pressable style={st.howCard} onPress={() => router.push('/plan')}>
          <Text style={st.howIcon}>✓</Text>
          <View style={{ flex: 1 }}>
            <Text style={st.howTitle}>This week's plan</Text>
            <Text style={st.howSub}>Bankers, ★, safe, medium and the wins-only slip, with your stakes</Text>
          </View>
          <Text style={st.howArrow}>→</Text>
        </Pressable>

        {rules.data && <RulesThisWeek data={rules.data} />}

        <SectionTitle>Build by game</SectionTitle>
        <View style={st.grid}>
          {(fx.data ?? []).map((f) => (
            <Pressable key={f.id} style={st.game} onPress={() => router.push({ pathname: '/games', params: { fixture: f.id } })}>
              <View style={st.gameRow}>
                <Crest short={f.home.short} colour={f.home.colour} size={26} />
                <Text style={st.gameTeams}>{f.home.short} v {f.away.short}</Text>
                <Crest short={f.away.short} colour={f.away.colour} size={26} />
              </View>
              <Text style={st.gameTime}>
                {new Date(`${f.date}T12:00:00`).toLocaleDateString('en-GB', { weekday: 'short' })} {f.time}
              </Text>
            </Pressable>
          ))}
        </View>

        <SectionTitle>Build by market</SectionTitle>
        <View style={st.grid}>
          {GROUPS.map((g) => (
            <Pressable key={g.key} style={st.market} onPress={() => router.push({ pathname: '/games', params: { group: g.key } })}>
              <Text style={st.marketText}>{g.label}</Text>
            </Pressable>
          ))}
        </View>

        {st_ && (
          <Sub style={{ textAlign: 'center', marginTop: 8 }}>
            Model trained on {st_.matches.toLocaleString()} {COMP_NAME[comp]} matches since {st_.seasons[0]}{comp === 'UCL' ? ' (team strength also uses domestic and European results)' : ''}
            {st_.last_result ? ` · results to ${st_.last_result}` : ''}
            {st_.live_odds && st_.odds_quota.remaining ? ` · ${st_.odds_quota.remaining} odds requests left` : ''}
          </Sub>
        )}
        {st_?.europe && (
          <Sub style={{ textAlign: 'center' }}>
            {st_.europe.games
              ? `Europe and cups: ${st_.europe.games} games for ${st_.europe.teams.length} Premier League sides`
                + (st_.europe.recent[0] ? ` · latest ${st_.europe.recent[0].team} ${st_.europe.recent[0].comp} v ${st_.europe.recent[0].opp} (${st_.europe.recent[0].date.slice(5)})` : '')
              : `Europe and cups: not loaded yet${st_.europe.health.errors.length ? ` (${st_.europe.health.errors.join(', ')})` : ', checking now'}`}
          </Sub>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

function RulesThisWeek({ data }: { data: RulesPage }) {
  useOddsFormat();
  const fired = data.rules
    .filter((r) => ['banker', 'star', 'rule', 'watch'].includes(r.tier))
    .flatMap((r) => r.upcoming.map((u) => ({ r, u })))
    .sort((a, b) => ['banker', 'star', 'rule', 'watch'].indexOf(a.r.tier) - ['banker', 'star', 'rule', 'watch'].indexOf(b.r.tier));
  return (
    <View style={{ gap: 8 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <SectionTitle>Your rules this week</SectionTitle>
        <View style={{ flexDirection: 'row', gap: 14 }}>
          <Pressable onPress={() => router.push('/diary')}><Text style={st.more}>Diary →</Text></Pressable>
          <Pressable onPress={() => router.push('/rules')}><Text style={st.more}>All rules →</Text></Pressable>
        </View>
      </View>
      {!fired.length && <Sub>None of your rules fire on the next 10 days of games.</Sub>}
      {fired.slice(0, 6).map(({ r, u }, i) => (
        <Pressable key={i} style={st.ruleRow} onPress={() => router.push(`/match/${encodeURIComponent(u.fixture.id)}`)}>
          <Text style={[st.ruleTier, { color: TIER_COLOUR[r.tier], borderColor: TIER_COLOUR[r.tier] }]}>{r.label}</Text>
          <View style={{ flex: 1 }}>
            <Text style={st.ruleMatch}>{u.fixture.home.short} v {u.fixture.away.short} · {r.title}</Text>
            <Text style={st.rulePick} numberOfLines={1}>
              {u.picks.map((p) => `${p.label} ${p.best ? odds(p.best.price) : ''}`).join(' · ') || u.text}
            </Text>
          </View>
        </Pressable>
      ))}
      {fired.length > 6 && (
        <Pressable onPress={() => router.push({ pathname: '/games', params: { rules: '1' } })}>
          <Text style={st.more}>See all {fired.length} in Games →</Text>
        </Pressable>
      )}
    </View>
  );
}

const st = StyleSheet.create({
  optLabel: { color: C.ink, fontWeight: '800', fontSize: 15, marginTop: 14, marginBottom: 6 },
  optRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  opt: { paddingHorizontal: 14, paddingVertical: 9, borderRadius: 12, borderWidth: 1, borderColor: C.line, backgroundColor: C.card2 },
  optOn: { backgroundColor: C.accent, borderColor: C.accent },
  optText: { color: C.ink, fontWeight: '700', fontSize: 14 },
  optTextOn: { color: C.bg },
  optHint: { color: C.sub, fontSize: 13, fontWeight: '500', marginTop: 6 },
  howCard: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: C.accentSoft, borderColor: C.accentLine, borderWidth: 1, borderRadius: 16, padding: 14 },
  howIcon: { width: 32, height: 32, borderRadius: 16, backgroundColor: C.accent, color: C.bg, textAlign: 'center', lineHeight: 32, fontWeight: '900', fontSize: 18, overflow: 'hidden' },
  howTitle: { color: C.ink, fontWeight: '800', fontSize: 16 },
  howSub: { color: C.sub, fontSize: 13, marginTop: 2 },
  howArrow: { color: C.accent, fontSize: 22, fontWeight: '800' },
  toggleRow: { flexDirection: 'row', alignItems: 'center', gap: 10, marginTop: 12, alignSelf: 'center' },
  box: { width: 20, height: 20, borderRadius: 6, borderWidth: 1.5, borderColor: C.line, alignItems: 'center', justifyContent: 'center' },
  toggleText: { color: C.ink, fontWeight: '700' },
  more: { color: C.accent, fontWeight: '700' },
  ruleRow: { flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: C.card, borderWidth: 1, borderColor: C.line, borderRadius: 14, padding: 12 },
  ruleTier: { fontSize: 10.5, fontWeight: '900', borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2, minWidth: 30, textAlign: 'center' },
  ruleMatch: { color: C.ink, fontWeight: '800', fontSize: 14 },
  rulePick: { color: C.sub, fontSize: 12.5, marginTop: 2 },
  brandRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  brand: { fontSize: 28, fontWeight: '900', color: C.ink, letterSpacing: -0.5 },
  badge: { flexDirection: 'row', alignItems: 'center', gap: 6, borderWidth: 1, borderColor: C.line, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 6 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  badgeText: { color: C.ink, fontWeight: '700', fontSize: 13 },
  panel: { paddingVertical: 8 },
  panelTitle: { fontSize: 20, fontWeight: '800', color: C.ink, textAlign: 'center', marginBottom: 8 },
  oddsRow: { flexDirection: 'row', alignItems: 'flex-start' },
  target: { fontSize: 24, fontWeight: '800', color: C.accent, width: 70, textAlign: 'right', marginTop: 6 },
  buildRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 12 },
  legsBox: { height: 48, paddingHorizontal: 16, borderRadius: 14, borderWidth: 1, borderColor: C.line, justifyContent: 'center' },
  legsText: { color: C.ink, fontWeight: '800', fontSize: 17 },
  err: { color: C.red, textAlign: 'center', marginTop: 8 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  game: { width: '48.4%', backgroundColor: C.accentSoft, borderColor: C.accentLine, borderWidth: 1, borderRadius: 16, paddingVertical: 14, alignItems: 'center', gap: 6 },
  gameRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  gameTeams: { color: C.ink, fontWeight: '800', fontSize: 16 },
  gameTime: { color: C.accent, fontSize: 13, fontWeight: '600' },
  market: { width: '48.4%', borderRadius: 999, borderWidth: 1, borderColor: C.accentLine, backgroundColor: C.accentSoft, paddingVertical: 15, alignItems: 'center' },
  marketText: { color: C.accent, fontWeight: '700', fontSize: 16 },
});
