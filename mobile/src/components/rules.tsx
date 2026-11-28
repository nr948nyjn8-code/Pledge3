import { router } from 'expo-router';
import { useOddsFormat } from '@/lib/oddsFormat';
import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import type { HitRec, NewsNote, RuleFired, RuleLeg, RuleTag, RuleTier } from '@/lib/api';
import { useSlip, legKey } from '@/lib/slip';
import { C, odds, pct } from '@/lib/theme';

export const TIER_COLOUR: Record<RuleTier, string> = {
  banker: C.green, star: C.amber, rule: C.accent, watch: C.blue, weigh: C.sub, warn: C.red,
};

/** Small coloured chips: BANKER, ★, RULE, SAFE UNDER, or red LEAVE OFF / COIN FLIP. */
export function RuleChips({ tags, style }: { tags?: RuleTag[]; style?: object }) {
  if (!tags?.length) return null;
  return (
    <View style={[{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }, style]}>
      {tags.map((t) => {
        const col = t.against ? C.red : TIER_COLOUR[t.tier];
        return (
          <View key={t.id + t.label} style={[st.chip, { borderColor: col }]}>
            <Text style={[st.chipText, { color: col }]}>{t.label}</Text>
            <Text style={st.chipTitle} numberOfLines={1}>{t.title}</Text>
            {t.news_against && !t.against && <Text style={[st.chipText, { color: C.amber }]}>⚠ NEWS</Text>}
          </View>
        );
      })}
    </View>
  );
}

export function recText(r?: HitRec | null) {
  return r && r.n ? `${r.hits}/${r.n} (${pct(r.rate)})` : '–';
}

/** One fired rule, with its suggested bets (tap to add) and both records. */
export function RuleBlock({ r, match, fixtureId }: { r: RuleFired; match: string; fixtureId: string }) {
  useOddsFormat();
  const slip = useSlip();
  const col = TIER_COLOUR[r.tier];
  const add = (l: RuleLeg) => {
    const key = legKey(fixtureId, l.market, l.selection);
    if (slip.has(key)) slip.remove(key);
    else slip.add({ fixture_id: fixtureId, market: l.market, selection: l.selection, label: l.label, market_name: l.market_name } as any, match);
  };
  return (
    <View style={[st.block, { borderLeftColor: col }]}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
        <Text style={[st.tier, { color: col, borderColor: col }]}>{r.label}</Text>
        <Text style={st.title} numberOfLines={2}>{r.title}</Text>
      </View>
      <Text style={st.text}>{r.text}</Text>
      {r.source === 'news' && <Text style={st.legMeta}>From this week's team news</Text>}
      <NewsNotes notes={r.news} />
      {r.picks.map((l) => {
        const on = slip.has(legKey(fixtureId, l.market, l.selection));
        return (
          <View key={l.market + l.selection} style={st.legRow}>
            <View style={{ flex: 1 }}>
              <Text style={st.legLabel}>{l.label}</Text>
              <Text style={st.legMeta}>
                Model {pct(l.model_prob)} · {l.best ? `best ${odds(l.best.price)}` : 'no price'}
                {l.backtest ? ` · past seasons ${recText(l.backtest)} vs ${pct(l.baseline)} in all games` : ''}
              </Text>
            </View>
            <Pressable onPress={() => add(l)} style={[st.add, on && { backgroundColor: C.accent }]}>
              <Text style={[st.addText, on && { color: C.bg }]}>{on ? 'ADDED' : 'ADD'}</Text>
            </Pressable>
          </View>
        );
      })}
      {r.avoid.map((l) => (
        <Text key={l.market + l.selection} style={st.avoid}>
          ✕ Leave off: {l.label}
          {l.backtest ? ` (landed ${recText(l.backtest)} in these games before, ${pct(l.baseline)} in all games)` : ''}
        </Text>
      ))}
      {r.your_record && <Text style={st.yours}>Your record: {r.your_record}</Text>}
    </View>
  );
}

const TONE: Record<NewsNote['tone'], { col: string; label: string }> = {
  supports: { col: C.green, label: 'NEWS BACKS IT' },
  against: { col: C.amber, label: 'NEWS AGAINST' },
  info: { col: C.sub, label: 'NEWS' },
};

/** What this week's news says about a rule: backs it up or argues against it. The rule itself still stands. */
export function NewsNotes({ notes }: { notes?: NewsNote[] }) {
  if (!notes?.length) return null;
  return (
    <View style={{ gap: 4 }}>
      {notes.map((n, i) => (
        <Text key={i} style={[st.text, { color: TONE[n.tone].col }]}>
          <Text style={{ fontWeight: '800', fontSize: 11 }}>{TONE[n.tone].label}  </Text>
          {n.text}
        </Text>
      ))}
    </View>
  );
}

export function RulesLink() {
  return (
    <Pressable onPress={() => router.push('/rules')}>
      <Text style={st.link}>All rules and their records →</Text>
    </Pressable>
  );
}

const st = StyleSheet.create({
  chip: { flexDirection: 'row', alignItems: 'center', gap: 5, borderWidth: 1, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 3, maxWidth: '100%' },
  chipText: { fontSize: 10.5, fontWeight: '900', letterSpacing: 0.4 },
  chipTitle: { fontSize: 11, color: C.sub, fontWeight: '600', flexShrink: 1 },
  block: { borderLeftWidth: 3, paddingLeft: 12, gap: 6 },
  tier: { fontSize: 10.5, fontWeight: '900', borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 1, letterSpacing: 0.4 },
  title: { flex: 1, color: C.ink, fontWeight: '800', fontSize: 15 },
  text: { color: C.sub, fontSize: 13.5, lineHeight: 19 },
  legRow: { flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: C.card2, borderRadius: 12, padding: 10 },
  legLabel: { color: C.ink, fontWeight: '800', fontSize: 14 },
  legMeta: { color: C.sub, fontSize: 11.5, marginTop: 2 },
  add: { borderWidth: 1.5, borderColor: C.accent, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 8, backgroundColor: C.accentSoft },
  addText: { color: C.accent, fontWeight: '900', fontSize: 12 },
  avoid: { color: C.red, fontSize: 12.5, fontWeight: '700' },
  yours: { color: C.faint, fontSize: 12 },
  link: { color: C.accent, fontWeight: '700', paddingVertical: 4 },
});
