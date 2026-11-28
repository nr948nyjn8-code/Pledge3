import { Stack, useLocalSearchParams } from 'expo-router';
import React from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { FormChart } from '@/components/FormChart';
import { Card, ErrorView, FormDots, H, Loading, Pill, Sub, Crest } from '@/components/ui';
import { api } from '@/lib/api';
import { useApi } from '@/lib/useApi';
import { C } from '@/lib/theme';

export default function TeamScreen() {
  const { name } = useLocalSearchParams<{ name: string }>();
  const q = useApi(() => api.team(name), [name]);
  if (q.loading && !q.data) return <Loading />;
  if (q.error || !q.data) return <ErrorView error={q.error ?? 'Not found'} onRetry={q.reload} />;
  const t = q.data;
  const syn = t.synopsis;
  return (
    <>
      <Stack.Screen options={{ title: t.name }} />
      <ScrollView contentContainerStyle={{ padding: 16, gap: 12, paddingBottom: 48 }}>
        <Card>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
            <Crest short={t.short} colour={t.colour} size={56} />
            <View style={{ flex: 1 }}>
              <Text style={st.name}>{t.name}</Text>
              <View style={{ flexDirection: 'row', gap: 6, marginTop: 6 }}>
                <Pill text={t.style} />
                <Pill text={t.tier} colour={C.sub} soft="#EEF0F4" />
              </View>
            </View>
          </View>
          {t.current && (
            <View style={st.statRow}>
              <Stat label="Played" v={t.current.played} />
              <Stat label="W-D-L" v={`${t.current.w}-${t.current.d}-${t.current.l}`} />
              <Stat label="Goals" v={`${t.current.gf}-${t.current.ga}`} />
              <Stat label="Points" v={t.current.points} />
            </View>
          )}
        </Card>

        <Card>
          <H right={<Pill text={syn.source === 'claude' ? 'AI synopsis' : 'Auto synopsis'} colour={syn.source === 'claude' ? C.green : C.sub} soft={syn.source === 'claude' ? C.greenSoft : C.card2} />}>
            Synopsis
          </H>
          <Text style={st.body}>{syn.synopsis}</Text>
          <List title="Strengths" items={syn.strengths} colour={C.green} />
          <List title="Weaknesses" items={syn.weaknesses} colour={C.red} />
          <List title="Betting angles" items={syn.betting_angles} colour={C.blue} />
          {t.style_season && <Sub style={{ marginTop: 10 }}>Style based on {t.style_season} shot, foul and corner data.</Sub>}
        </Card>

        <Card>
          <H>Style by season</H>
          {t.history.slice().reverse().map((h) => (
            <View key={h.season} style={st.histRow}>
              <Text style={st.histSeason}>{h.season}</Text>
              <Text style={st.histPos}>{h.position ? `${h.position}${ord(h.position)}` : '–'}</Text>
              <Text style={st.histStyle} numberOfLines={1}>{h.style ?? 'No stats yet'}</Text>
              <Text style={st.histGoals}>{h.per_game.goals_for?.toFixed(2)} / {h.per_game.goals_against?.toFixed(2)}</Text>
            </View>
          ))}
          <Sub style={{ marginTop: 6 }}>Goals scored / conceded per game.</Sub>
        </Card>

        {t.style_record.length > 0 && (
          <Card>
            <H>Record by opponent tier ({t.style_record[0].season})</H>
            {t.style_record.map((r) => (
              <View key={r.tier} style={st.histRow}>
                <Text style={[st.histStyle, { flex: 1.2 }]}>vs {r.tier}</Text>
                <Text style={st.histGoals}>{r.w}W {r.d}D {r.l}L</Text>
                <Text style={st.histGoals}>{r.gf}-{r.ga}</Text>
              </View>
            ))}
          </Card>
        )}

        <Card>
          <H>Season phases (last 3 seasons)</H>
          {t.phases.map((p) => (
            <View key={p.key} style={st.histRow}>
              <Text style={[st.histStyle, { flex: 1.6 }]}>{p.label}</Text>
              <Text style={st.histGoals}>{p.points?.toFixed(2)} pts/g</Text>
              <Text style={st.histGoals}>{p.goals_for?.toFixed(1)}-{p.goals_against?.toFixed(1)}</Text>
            </View>
          ))}
        </Card>

        <Card>
          <H right={<FormDots results={t.recent.slice(-6).map((r) => r.result)} />}>Trends</H>
          <FormChart rows={t.recent} team={t.name} />
        </Card>
      </ScrollView>
    </>
  );
}

const ord = (n: number) => (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th');

function Stat({ label, v }: { label: string; v: string | number }) {
  return (
    <View style={{ alignItems: 'center', flex: 1 }}>
      <Text style={st.statV}>{v}</Text>
      <Text style={st.statL}>{label}</Text>
    </View>
  );
}

function List({ title, items, colour }: { title: string; items: string[]; colour: string }) {
  if (!items?.length) return null;
  return (
    <View style={{ marginTop: 12 }}>
      <Text style={[st.listTitle, { color: colour }]}>{title}</Text>
      {items.map((i) => <Text key={i} style={st.listItem}>• {i}</Text>)}
    </View>
  );
}

const st = StyleSheet.create({
  name: { fontSize: 22, fontWeight: '800', color: C.ink },
  statRow: { flexDirection: 'row', marginTop: 16, borderTopWidth: 1, borderColor: C.line, paddingTop: 12 },
  statV: { fontSize: 17, fontWeight: '800', color: C.ink },
  statL: { fontSize: 11, color: C.sub, marginTop: 2 },
  body: { fontSize: 14, color: C.ink, lineHeight: 21 },
  listTitle: { fontSize: 12, fontWeight: '800', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 4 },
  listItem: { fontSize: 14, color: C.ink, lineHeight: 21 },
  histRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 8, borderBottomWidth: 1, borderColor: C.line, gap: 8 },
  histSeason: { width: 58, fontSize: 13, color: C.sub, fontWeight: '600' },
  histPos: { width: 34, fontSize: 13, fontWeight: '800', color: C.ink },
  histStyle: { flex: 1, fontSize: 13, color: C.ink },
  histGoals: { fontSize: 13, color: C.ink, fontWeight: '600' },
});
