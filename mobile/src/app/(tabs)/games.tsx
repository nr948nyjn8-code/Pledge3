import { useLocalSearchParams } from 'expo-router';
import React, { useEffect, useMemo, useState } from 'react';
import { FlatList, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { BetCard } from '@/components/BetCard';
import { Chip, Crest, ErrorView, Loading, Sub } from '@/components/ui';
import { api } from '@/lib/api';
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

export default function Games() {
  const params = useLocalSearchParams<{ fixture?: string; group?: string; rules?: string }>();
  const slip = useSlip();
  const [fixtures, setFixtures] = useState<string[]>([]);
  const [groups, setGroups] = useState<string[]>([]);
  const [minProb, setMinProb] = useState(0.55);
  const [sort, setSort] = useState('chance');
  const [favOnly, setFavOnly] = useState(false);
  const [rulesOnly, setRulesOnly] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [plan] = usePlan();

  // arriving from Home with a game or market chosen
  useEffect(() => {
    if (params.fixture) { setFixtures([params.fixture]); setMinProb(0); setSort('kickoff'); }
    if (params.group) setGroups([params.group]);
    if (params.rules) { setRulesOnly(true); setMinProb(0); }
  }, [params.fixture, params.group, params.rules]);

  const fx = useApi(() => api.fixtures(10));
  const q = useApi(() => api.cards({ fixtures, groups, min_prob: minProb, sort, rules: rulesOnly, drop: droppedFamilies(plan) }), [fixtures.join(), groups.join(), minProb, sort, rulesOnly, plan.dropped.join()]);

  const cards = useMemo(
    () => (q.data?.cards ?? []).filter((c) => !favOnly || slip.favourites.includes(c.id)),
    [q.data, favOnly, slip.favourites],
  );
  const toggle = (list: string[], set: (v: string[]) => void, v: string) =>
    set(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const open = (p: Panel) => setPanel(panel === p ? null : p);

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg }} edges={['top']}>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={st.filters} style={{ flexGrow: 0 }}>
        <Chip label={`Games${fixtures.length ? ` (${fixtures.length})` : ''} ▾`} active={panel === 'games' || fixtures.length > 0} onPress={() => open('games')} />
        <Chip label={`Markets${groups.length ? ` (${groups.length})` : ''} ▾`} active={panel === 'markets' || groups.length > 0} onPress={() => open('markets')} />
        <Chip label={`${minProb ? `${Math.round(minProb * 100)}%+` : 'Any %'} ▾`} accent={minProb > 0} onPress={() => open('chance')} />
        <Chip label={`${SORTS.find((s) => s.key === sort)?.label} ▾`} active={panel === 'sort'} onPress={() => open('sort')} />
        <Chip label="★ My rules" active={rulesOnly} onPress={() => setRulesOnly(!rulesOnly)} />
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
          keyExtractor={(c) => c.id}
          contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 40 }}
          renderItem={({ item }) => <BetCard card={item} />}
          ListEmptyComponent={<Sub style={{ textAlign: 'center', marginTop: 40 }}>{rulesOnly ? 'None of your rules fire on these games. Try a lower chance or more games.' : 'No bets match these filters. Try a lower chance or more markets.'}</Sub>}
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
