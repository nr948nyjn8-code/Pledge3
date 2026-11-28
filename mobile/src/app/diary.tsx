import { router } from 'expo-router';
import React, { useCallback, useEffect, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { Card, H, Loading, Sub } from '@/components/ui';
import { DiaryEntry, factorTable, lastRound, setVerdict, syncDiary } from '@/lib/diary';
import { C, kickoff, pct } from '@/lib/theme';

/** Every bet the app suggested, how it did, and which factors win. */
export default function DiaryScreen() {
  const [d, setD] = useState<DiaryEntry[] | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { setBusy(true); setD(await syncDiary()); setBusy(false); }, []);
  useEffect(() => { load(); }, [load]);
  if (!d) return <Loading />;
  const settled = d.filter((e) => e.status !== 'pending');
  const won = settled.filter((e) => e.status === 'won').length;
  const rows = factorTable(d).filter((r) => r.n >= 1);
  const round = lastRound(d);
  const roundWon = round.filter((e) => e.status === 'won').length;
  const losses = settled.filter((e) => e.status === 'lost');
  const tag = async (key: string, v: 'style' | 'luck') => setD(await setVerdict(key, v));
  return (
    <ScrollView contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 48 }}
      refreshControl={<RefreshControl refreshing={busy} onRefresh={load} tintColor={C.accent} />}>
      <Card style={{ gap: 6 }}>
        <H>Results diary</H>
        <Text style={st.big}>{settled.length ? `${won}/${settled.length} landed (${pct(won / settled.length)})` : 'No results yet'}</Text>
        <Sub>
          Every bet the app suggests (your rule picks, plus picks the confidence meter rates strong) is logged here with
          the factors behind it, then settled after the game. Over time the table below shows which factors actually
          win. The diary is kept on this phone, and it fills in each time you open the app.
        </Sub>
      </Card>

      {!!round.length && (
        <Card style={{ gap: 8 }}>
          <H>Round review</H>
          <Text style={st.text}>
            Last round: {roundWon}/{round.length} landed. For each loss, was it style (the read was wrong) or bad luck
            (the read was right, the result wasn't)? Only style losses are a reason to change a rule.
          </Text>
          {round.filter((e) => e.status === 'lost').map((e) => (
            <View key={e.key} style={{ gap: 4 }}>
              <Text style={[st.text, { fontWeight: '700' }]}>{e.label} · {e.home} v {e.away} {e.score ?? ''}</Text>
              <View style={st.row}>
                {(['style', 'luck'] as const).map((v) => (
                  <Pressable key={v} onPress={() => tag(e.key, v)}
                    style={[st.btn, e.verdict === v && { borderColor: v === 'style' ? C.red : C.accent, backgroundColor: v === 'style' ? C.redSoft : C.accentSoft }]}>
                    <Text style={[st.btnText, e.verdict === v && { color: v === 'style' ? C.red : C.accent }]}>{v === 'style' ? 'Style' : 'Bad luck'}</Text>
                  </Pressable>
                ))}
              </View>
            </View>
          ))}
          {!!losses.length && (
            <Text style={st.meta}>
              All losses so far: {losses.filter((e) => e.verdict === 'style').length} style, {losses.filter((e) => e.verdict === 'luck').length} bad
              luck, {losses.filter((e) => !e.verdict).length} not reviewed.
            </Text>
          )}
        </Card>
      )}

      {!!rows.length && (
        <Card style={{ gap: 8 }}>
          <H>Which factors win</H>
          <View style={st.row}><Text style={[st.th, { flex: 1 }]}>FACTOR</Text><Text style={st.th}>RECORD</Text></View>
          {rows.map((r) => (
            <View key={r.label} style={st.row}>
              <Text style={[st.text, { flex: 1 }]}>{r.label}</Text>
              <Text style={[st.text, { fontWeight: '800', color: r.n < 5 ? C.sub : r.won / r.n >= 0.6 ? C.green : r.won / r.n < 0.45 ? C.red : C.ink }]}>
                {r.won}/{r.n}{r.n >= 5 ? ` · ${pct(r.won / r.n)}` : ''}
              </Text>
            </View>
          ))}
          <Text style={st.meta}>Grey = fewer than 5 bets, too few to judge. Like your own rule: decide "style or bad luck" before changing anything.</Text>
        </Card>
      )}

      <Card style={{ gap: 10 }}>
        <H>All bets</H>
        {!d.length && <Sub>Nothing logged yet. Suggestions for the next 7 days are added when you open this page or the Home screen.</Sub>}
        {d.map((e) => {
          const col = e.status === 'won' ? C.green : e.status === 'lost' ? C.red : C.sub;
          return (
            <Pressable key={e.key} onPress={() => router.push(`/match/${encodeURIComponent(e.fixture_id)}`)} style={{ gap: 2 }}>
              <View style={st.row}>
                <Text style={[st.text, { flex: 1, fontWeight: '700' }]}>{e.label}</Text>
                <Text style={[st.tag, { color: col, borderColor: col }]}>{e.status === 'pending' ? 'PENDING' : `${e.status.toUpperCase()} ${e.score ?? ''}`}</Text>
              </View>
              <Text style={st.meta}>{e.home} v {e.away} · {kickoff(e.date, e.time)} · model {pct(e.model_prob)}{e.odds ? ` · odds ${e.odds}` : ''}</Text>
              <Text style={st.meta}>
                {e.rules.length ? `Rules: ${e.rules.join(', ')} · ` : ''}Meter {e.confidence.for} for, {e.confidence.against} against
                {e.verdict ? ` · ${e.verdict === 'style' ? 'style loss' : 'bad luck'}` : ''}
              </Text>
            </Pressable>
          );
        })}
      </Card>
    </ScrollView>
  );
}

const st = StyleSheet.create({
  big: { fontSize: 22, fontWeight: '800', color: C.ink },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  th: { fontSize: 11, color: C.faint, fontWeight: '800', letterSpacing: 0.6 },
  text: { fontSize: 14, color: C.ink, lineHeight: 20 },
  meta: { fontSize: 12, color: C.sub, lineHeight: 17 },
  btn: { borderWidth: 1, borderColor: C.line, borderRadius: 999, paddingHorizontal: 14, paddingVertical: 6 },
  btnText: { color: C.sub, fontWeight: '700', fontSize: 13 },
  tag: { fontSize: 10, fontWeight: '800', borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2, overflow: 'hidden' },
});
