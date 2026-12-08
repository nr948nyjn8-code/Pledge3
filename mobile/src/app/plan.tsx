import { router } from 'expo-router';
import React, { useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { Button, Card, Chip, H, Loading, Sub } from '@/components/ui';
import { api, PlanPick, WeekPlan } from '@/lib/api';
import { COMP_NAME, CompSwitch, useComp } from '@/lib/competition';
import { useOddsFormat } from '@/lib/oddsFormat';
import { DROPPABLE, droppedFamilies, PlanSettings, savePlan, usePlan } from '@/lib/plan';
import { legKey, useSlip } from '@/lib/slip';
import { useApi } from '@/lib/useApi';
import { C, kickoff, odds, pct } from '@/lib/theme';

type TierKey = keyof WeekPlan;
const TIERS: { key: TierKey; stake: keyof PlanSettings['stakes']; title: string; colour: string; blurb: string }[] = [
  { key: 'bankers', stake: 'banker', title: 'Bankers', colour: C.green, blurb: 'Under 4.5 in both-need-it games, and Rule 4.' },
  { key: 'stars', stake: 'star', title: '★ Style against the odds', colour: C.accent, blurb: 'The style matchup disagrees with the odds or table. Double chance on the side the style favours.' },
  { key: 'safe', stake: 'safe', title: 'Safe picks', colour: C.blue, blurb: 'Best pick per game the model rates 72%+, with the confidence meter not against it.' },
  { key: 'medium', stake: 'medium', title: 'Medium picks', colour: C.amber, blurb: 'Best pick per game at 55 to 72%.' },
  { key: 'wins_only', stake: 'wins', title: 'Wins-only slip', colour: C.ink, blurb: 'Straight wins only, 50%+. No draws, no double chance.' },
];

/** This week in Andre's format, plus his basics (stakes, free bets, Number One list, dropped markets). */
export default function PlanScreen() {
  useOddsFormat();
  const [plan, ready] = usePlan();
  const [editing, setEditing] = useState(false);
  const q = useApi(
    () => (ready ? api.plan({ days: 7, drop: droppedFamilies(plan), number_one: plan.numberOne }) : new Promise<WeekPlan>(() => {})),
    [ready, plan.dropped.join(), plan.numberOne.join()],
  );
  const slip = useSlip();

  const addTier = (picks: PlanPick[]) => {
    slip.addMany(picks.map((p) => ({
      key: legKey(p.fixture.id, p.market, p.selection), fixture_id: p.fixture.id, market: p.market, selection: p.selection,
      label: p.label, market_name: p.market_name, match: `${p.fixture.home.short} v ${p.fixture.away.short}`, bookmaker: null,
    })));
    router.push('/slips');
  };

  const total = q.data ? Object.values(q.data).reduce((n, l) => n + l.length, 0) : 0;
  return (
    <ScrollView contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 48 }}
      refreshControl={<RefreshControl refreshing={q.loading} onRefresh={q.reload} tintColor={C.accent} />}>
      <CompSwitch />
      <Card style={{ gap: 6 }}>
        <H right={<Pressable onPress={() => setEditing(!editing)}><Text style={st.link}>{editing ? 'Done' : 'Edit my plan'}</Text></Pressable>}>
          This week's plan
        </H>
        <Sub>
          Next 7 days in your format. Coin flips and anything a rule says to leave off never appear
          {plan.dropped.length ? `, and your dropped markets (${DROPPABLE.filter((d) => plan.dropped.includes(d.key)).map((d) => d.label.toLowerCase()).join(', ')}) are left out` : ''}.
          {plan.numberOne.length ? ` Games with your Number One teams come first, marked ①.` : ''}
        </Sub>
        <Basics plan={plan} />
      </Card>

      {editing && <Editor plan={plan} />}

      {!q.data && <Loading />}
      {q.error && <Sub style={{ color: C.red }}>{q.error}</Sub>}
      {q.data && !total && <Sub>Nothing qualifies this week.</Sub>}
      {q.data && TIERS.map((t) => {
        const picks = q.data![t.key];
        if (!picks.length) return null;
        const stake = plan.stakes[t.stake];
        return (
          <Card key={t.key} style={{ gap: 8 }}>
            <View style={st.row}>
              <Text style={[st.tier, { color: t.colour }]}>{t.title}</Text>
              {!!stake && <Text style={st.stake}>Stake {stake}</Text>}
            </View>
            <Text style={st.meta}>{t.blurb}</Text>
            {picks.map((p, i) => (
              <Pressable key={i} onPress={() => router.push(`/match/${encodeURIComponent(p.fixture.id)}`)} style={st.pick}>
                <View style={st.row}>
                  <Text style={[st.text, { flex: 1, fontWeight: '800' }]}>{p.number_one ? '① ' : ''}{p.label}</Text>
                  <Text style={st.price}>{p.best ? odds(p.best.price) : '–'}</Text>
                </View>
                <Text style={st.meta}>
                  {p.fixture.home.short} v {p.fixture.away.short} · {kickoff(p.fixture.date, p.fixture.time)} · model {pct(p.model_prob)} · meter {p.confidence.level}
                </Text>
                {t.key === 'stars' && p.confidence.level === 'weak' && <Text style={[st.meta, { color: C.amber }]}>Long shot: the model gives it under 40% or the meter is against it.</Text>}
              </Pressable>
            ))}
            {t.key !== 'stars' && picks.length > 1 && (
              <Button title={`Put these ${picks.length} on a slip`} tone="ghost" onPress={() => addTier(picks)} />
            )}
          </Card>
        );
      })}

      <Card style={{ gap: 6 }}>
        <H>After each round</H>
        <Sub>
          Your workflow: review every result, decide whether a loss was style (the read was wrong) or bad luck (the read was
          right, the ball wasn't), and only change a rule when the pattern holds up in testing. The Results diary does the
          logging and lets you tag each loss. Every rule and watch item is backtested on past seasons on the Your rules page.
        </Sub>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Button title="Review results" onPress={() => router.push('/diary')} style={{ flex: 1 }} />
          <Button title="Rule tests" tone="ghost" onPress={() => router.push('/rules')} style={{ flex: 1 }} />
        </View>
      </Card>
    </ScrollView>
  );
}

function Basics({ plan }: { plan: PlanSettings }) {
  const { comp } = useComp();
  const bits = [
    plan.when && `Analyse: ${plan.when}`,
    plan.freeBets && `Free bets: ${plan.freeBets}`,
    plan.numberOne.length ? `Number One: ${plan.numberOne.join(', ')}` : '',
    `League: ${COMP_NAME[comp]}`,
  ].filter(Boolean);
  return <Text style={st.meta}>{bits.join(' · ')}</Text>;
}

function Editor({ plan }: { plan: PlanSettings }) {
  const teams = useApi(() => api.teams());
  const set = (patch: Partial<PlanSettings>) => savePlan({ ...plan, ...patch });
  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <Card style={{ gap: 10 }}>
      <H>My plan</H>
      <Sub>Saved on this phone. Leave a box empty if it doesn't apply.</Sub>

      <Text style={st.label}>STAKES</Text>
      {TIERS.map((t) => (
        <View key={t.key} style={st.row}>
          <Text style={[st.text, { flex: 1 }]}>{t.title}</Text>
          <TextInput value={plan.stakes[t.stake]} placeholder="e.g. £5" placeholderTextColor={C.faint} style={st.input}
            onChangeText={(v) => set({ stakes: { ...plan.stakes, [t.stake]: v } })} />
        </View>
      ))}

      <Text style={st.label}>FREE BETS</Text>
      <TextInput value={plan.freeBets} onChangeText={(v) => set({ freeBets: v })} placeholder="e.g. use on the medium slip"
        placeholderTextColor={C.faint} style={[st.input, st.wide]} />

      <Text style={st.label}>WHEN YOU ANALYSE</Text>
      <TextInput value={plan.when} onChangeText={(v) => set({ when: v })} placeholder="e.g. Friday evening, after team news"
        placeholderTextColor={C.faint} style={[st.input, st.wide]} />

      <Text style={st.label}>MARKETS YOU'VE DROPPED</Text>
      <View style={st.chips}>
        {DROPPABLE.map((d) => (
          <Chip key={d.key} label={plan.dropped.includes(d.key) ? `✕ ${d.label}` : d.label} active={plan.dropped.includes(d.key)}
            onPress={() => set({ dropped: toggle(plan.dropped, d.key) })} />
        ))}
      </View>
      <Text style={st.meta}>Dropped markets are hidden in Games, the plan and Build slip.</Text>

      <Text style={st.label}>YOUR NUMBER ONE LIST</Text>
      <View style={st.chips}>
        {(teams.data ?? []).map((t) => (
          <Chip key={t.name} label={t.short} active={plan.numberOne.includes(t.name)}
            onPress={() => set({ numberOne: toggle(plan.numberOne, t.name) })} />
        ))}
      </View>
      <Text style={st.meta}>Teams you trust most. Their games go to the top of each list.</Text>
    </Card>
  );
}

const st = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  link: { color: C.accent, fontWeight: '700' },
  tier: { flex: 1, fontSize: 16, fontWeight: '900' },
  stake: { color: C.accent, fontWeight: '800', fontSize: 13 },
  pick: { gap: 2, paddingVertical: 6, borderTopWidth: 1, borderTopColor: C.line },
  price: { color: C.accent, fontWeight: '800', fontSize: 15 },
  text: { fontSize: 14, color: C.ink, lineHeight: 20 },
  meta: { fontSize: 12, color: C.sub, lineHeight: 17 },
  label: { fontSize: 11, color: C.faint, fontWeight: '800', letterSpacing: 0.6, marginTop: 4 },
  input: { borderWidth: 1, borderColor: C.line, borderRadius: 10, paddingHorizontal: 10, paddingVertical: 8, width: 110, fontSize: 15, fontWeight: '700', color: C.ink, backgroundColor: C.card2 },
  wide: { width: '100%' },
});
