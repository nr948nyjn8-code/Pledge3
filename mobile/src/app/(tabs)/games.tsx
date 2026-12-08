import { useLocalSearchParams } from 'expo-router';
import React, { useEffect, useMemo, useState } from 'react';
import { FlatList, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { BetCard } from '@/components/BetCard';
import { Chip, Crest, ErrorView, Loading, Sub } from '@/components/ui';
import { api, type BetCardData } from '@/lib/api';
import { CompSwitch } from '@/lib/competition';
import { droppedFamilies, usePlan } from '@/lib/plan';
import { useSlip } from '@/lib/slip';
import { useApi } from '@/lib/useApi';
import { C } from '@/lib/theme';

const CHANCES = [0, 0.5, 0.55, 0.6, 0.65, 0.7, 0.8];
const SORTS = [
  { key: 'chance', label: 'Most likely' },
  { key: 'value', label: 'Best value' },
  { key: 'odds', label: 'Biggest odds' },
  { key: 'kickoff', label: 'Kick-off' },
  { key: 'rules', label: 'Your rules first' },
];
const GROUPS = ['Result', 'Goals', 'Team goals', 'Defence'];

type Panel = null | 'games' | 'markets' | 'chance' | 'sort';

// defined once (not inside the screen) so the list can skip redrawing cards that did not change
const keyOf = (c: BetCardData) => `${c.id}|${c.default}`;
const renderCard = ({ item }: { item: BetCardData }) => <BetCard card={item} />;

export default function Games() {
  const params = useLocalSearchParams<{ fixture?: string; group?: string; rules?: string }>();
  const slip = useSlip();
  const [fixtures, setFixtures] = useState<string[]>([]);
  const [groups, setGroups] = useState<string[]>([]);
  const [minProb, setMinProb] = useState(0.55);
  const [sort, setSort] = useState('chance');
  const [favOnly, setFavOnly] = useState(false);
  // null = all bets; 'all' = anything my rules back; 'banker' / 'star' = just those
  const [ruleFilter, setRuleFilter] = useState<null | 'all' | 'banker' | 'star'>(null);
  const rulesOnly = ruleFilter !== null;
  const pickRule = (f: 'all' | 'banker' | 'star') => { setRuleFilter(ruleFilter === f ? null : f); if (ruleFilter !== f) setMinProb(0); };
  const [panel, setPanel] = useState<Panel>(null);
  const [plan] = usePlan();

  // arriving from Home with a game or market chosen
  useEffect(() => {
    if (params.fixture) { setFixtures([params.fixture]); setMinProb(0); setSort('kickoff'); }
    if (params.group) setGroups([params.group]);
    if (params.rules) { setRuleFilter('all'); setMinProb(0); }
  }, [params.fixture, params.group, params.rules]);

  const fx = useApi(() => api.fixtures(10));
  const q = useApi(() => api.cards({ fixtures, groups, min_prob: minProb, sort, rules: ruleFilter === 'all', tiers: ruleFilter === 'banker' || ruleFilter === 'star' ? [ruleFilter] : [], drop: droppedFamilies(plan) }), [fixtures.join(), groups.join(), minProb, sort, ruleFilter, plan.dropped.join()]);

  const cards = useMemo(
    () => (q.data?.cards ?? []).filter((c) => !favOnly || slip.favourites.includes(c.id)),
    [q.data, favOnly, slip.favourites],
  );
  const toggle = (list: string[], set: (v: string[]) => void, v: string) =>
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const open = (p: Panel) => setPanel(panel === p ? null : p);

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg }} edges={['top']}>
      <View style={{ paddingHorizontal: 12, paddingTop: 8 }}><CompSwitch /></View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={st.filters} style={{ flexGrow: 0 }}>
        <Chip label="Bankers" active={ruleFilter === 'banker'} onPress={() => pickRule('banker')} />
        <Chip label="★ picks" active={ruleFilter === 'star'} onPress={() => pickRule('star')} />
        <Chip label="All my rules" active={ruleFilter === 'all'} onPress={() => pickRule('all')} />
        <Chip label={`Games${fixtures.length ? ` (${fixtures.length})` : ''} ▾`} active={panel === 'games' || fixtures.length > 0} onPress={() => open('games')} />
        <Chip label={`Markets${groups.length ? ` (${groups.length})` : ''} ▾`} active={panel === 'markets' || groups.length > 0} onPress={() => open('markets')} />
        <Chip label={`${minProb ? `${Math.round(minProb * 100)}%+` : 'Any %'} ▾`} accent={minProb > 0} onPress={() => open('chance')} />
        <Chip label={`${SORTS.find((s) => s.key === sort)?.label} ▾`} active={panel === 'sort'} onPress={() => open('sort')} />
        <Chip label={favOnly ? '♥' : '♡'} active={favOnly} onPress={() => setFavOnly(!favOnly)} />
      </ScrollView>

      {panel && (
        <View style={st.panel}>
          {panel === 'games' && (
            <View style={st.wrap}>
              <Chip label="All games" active={!fixtures.length} onPress={() => setFixtures([])} />
              {(fx.data ?? []).map((f) => (
                <Pressable key={f.id} onPress={() => toggle(fixtures, setFixtures, f.id)}
                  style={[st.gameChip, fixtures.includes(f.id) && st.gameChipOn]}>
                  <Crest short={f.home.short} colour={f.home.colour} size={20} />
                  <Text style={st.gameChipText}>{f.home.short} v {f.away.short}</Text>
                  <Crest short={f.away.short} colour={f.away.colour} size={20} />
                </Pressable>
              ))}
            </View>
          )}
          {panel === 'markets' && (
            <View style={st.wrap}>
              <Chip label="All markets" active={!groups.length} onPress={() => setGroups([])} />
              {GROUPS.map((g) => <Chip key={g} label={g} active={groups.includes(g)} onPress={() => toggle(groups, setGroups, g)} />)}
            </View>
          )}
          {panel === 'chance' && (
            <View>
              <View style={st.wrap}>
                {CHANCES.map((c) => (
                  <Chip key={c} label={c ? `${Math.round(c * 100)}%+` : 'Any'} active={minProb === c} onPress={() => { setMinProb(c); setPanel(null); }} />
                ))}
              </View>
              <Sub style={{ marginTop: 8 }}>Only show bets the model gives at least this chance of landing.</Sub>
            </View>
          )}
          {panel === 'sort' && (
            <View style={st.wrap}>
              {SORTS.map((s) => <Chip key={s.key} label={s.label} active={sort === s.key} onPress={() => { setSort(s.key); setPanel(null); }} />)}
            </View>
          )}
        </View>
      )}

      {q.loading && !q.data ? (
        <Loading />
      ) : q.error ? (
        <ErrorView error={q.error} onRetry={q.reload} />
      ) : (
        <FlatList
          data={cards}
          keyExtractor={keyOf}
          contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 40 }}
          renderItem={renderCard}
          maxToRenderPerBatch={6}
          windowSize={7}
          removeClippedSubviews
          ListEmptyComponent={<Sub style={{ textAlign: 'center', marginTop: 40 }}>{ruleFilter === 'banker' ? 'No bankers on these games yet. Bankers are under 4.5 in both-need-it games and Rule 4.' : ruleFilter === 'star' ? 'No ★ games right now.' : rulesOnly ? 'None of your rules fire on these games. Try a lower chance or more games.' : 'No bets match these filters. Try a lower chance or more markets.'}</Sub>}
          initialNumToRender={6}
        />
      )}
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  filters: { gap: 8, paddingHorizontal: 12, paddingVertical: 10 },
  panel: { marginHorizontal: 12, marginBottom: 4, padding: 12, backgroundColor: C.card, borderRadius: 16, borderWidth: 1, borderColor: C.line },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  gameChip: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 7, borderRadius: 12, borderWidth: 1, borderColor: C.line },
  gameChipOn: { borderColor: C.accentLine, backgroundColor: C.accentSoft },
  gameChipText: { color: C.ink, fontWeight: '700', fontSize: 13 },
});
