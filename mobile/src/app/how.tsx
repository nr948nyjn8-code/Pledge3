import { router } from 'expo-router';
import React from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { C } from '@/lib/theme';

// Plain-English guide for first-time users. Keep each step short.
const STEPS: { n: string; title: string; body: string }[] = [
  {
    n: '1',
    title: 'Pick how you like your odds',
    body: 'At the top of Home, tap Fractions (like 6/4) or Decimals (like 2.50). The whole app switches over.',
  },
  {
    n: '2',
    title: 'Let it build a bet for you',
    body: 'Slide to the payout you want (5x means a £10 bet returns about £50), choose how many games, then tap Build slip. It picks the bets our model rates best.',
  },
  {
    n: '3',
    title: 'Or browse the games yourself',
    body: 'The Games tab lists bets for every match. Tap ADD on any you like, and they go into My Slips.',
  },
  {
    n: '4',
    title: 'Check your slip before you bet',
    body: 'My Slips shows the total odds, the chance of it landing, and which bookmaker pays the most. Save slips you like.',
  },
];

const READ: { label: string; colour: string; body: string }[] = [
  { label: '75% MODEL', colour: C.green, body: 'How likely our model thinks the bet is to win. Higher is safer.' },
  { label: '+3.0 EDGE', colour: C.green, body: 'Green means the bookmaker is paying more than the bet is worth. Red means less.' },
  { label: 'LAST 5', colour: C.ink, body: 'How the bet would have done in each team\'s last 5 games. Full bars are good.' },
  { label: '8/10 L10 HIT', colour: C.ink, body: 'How many of the last 10 games this bet would have won.' },
  { label: 'WHY', colour: C.accent, body: 'Tap it for the reasons in plain words: form, team news, injuries, head to head.' },
];

const TAGS: { label: string; colour: string; body: string }[] = [
  { label: 'BANKER', colour: C.green, body: 'Our strongest picks, backed by tested rules.' },
  { label: 'RULE', colour: C.accent, body: 'A tested betting rule likes this bet.' },
  { label: '★', colour: C.accent, body: 'The numbers disagree with the bookmakers. A possible hidden gem.' },
  { label: 'COIN FLIP', colour: C.red, body: 'Too close to call, so we keep it off auto-built slips.' },
  { label: 'LEAVE OFF', colour: C.red, body: 'A rule says to avoid this one.' },
];

export default function How() {
  return (
    <ScrollView style={{ backgroundColor: C.bg }} contentContainerStyle={st.page}>
      <View style={st.hero}>
        <Text style={st.heroTitle}>Smarter Premier League bets in four taps</Text>
        <Text style={st.heroSub}>
          PL Edge looks at the stats and the real-life news (injuries, team news, tired legs after Europe) and tells you which
          bets are actually worth it.
        </Text>
      </View>

      <Text style={st.section}>How to use it</Text>
      {STEPS.map((s) => (
        <View key={s.n} style={st.step}>
          <View style={st.num}><Text style={st.numText}>{s.n}</Text></View>
          <View style={{ flex: 1 }}>
            <Text style={st.stepTitle}>{s.title}</Text>
            <Text style={st.body}>{s.body}</Text>
          </View>
        </View>
      ))}

      <Text style={st.section}>Reading a bet card</Text>
      <View style={st.card}>
        {READ.map((r) => (
          <View key={r.label} style={st.row}>
            <Text style={[st.tag, { color: r.colour }]}>{r.label}</Text>
            <Text style={[st.body, { flex: 1 }]}>{r.body}</Text>
          </View>
        ))}
      </View>

      <Text style={st.section}>What the badges mean</Text>
      <View style={st.card}>
        {TAGS.map((r) => (
          <View key={r.label} style={st.row}>
            <Text style={[st.badge, { color: r.colour, borderColor: r.colour }]}>{r.label}</Text>
            <Text style={[st.body, { flex: 1 }]}>{r.body}</Text>
          </View>
        ))}
      </View>

      <View style={st.note}>
        <Text style={st.noteTitle}>Good to know</Text>
        <Text style={st.body}>
          "Demo odds" at the top means the prices are examples, not real bookmaker prices. No model can promise a win, so bet
          only what you can afford to lose. 18+ only. Free help: BeGambleAware.org.
        </Text>
      </View>

      <Pressable style={st.cta} onPress={() => router.back()}>
        <Text style={st.ctaText}>Got it, let's go</Text>
      </Pressable>
    </ScrollView>
  );
}

const st = StyleSheet.create({
  page: { padding: 16, gap: 12, paddingBottom: 48 },
  hero: { backgroundColor: C.accentSoft, borderColor: C.accentLine, borderWidth: 1, borderRadius: 18, padding: 18, gap: 8 },
  heroTitle: { color: C.accent, fontSize: 24, fontWeight: '900', lineHeight: 30 },
  heroSub: { color: C.ink, fontSize: 15, lineHeight: 22 },
  section: { color: C.ink, fontSize: 19, fontWeight: '800', marginTop: 10 },
  step: { flexDirection: 'row', gap: 12, backgroundColor: C.card, borderRadius: 16, padding: 14, borderWidth: 1, borderColor: C.line },
  num: { width: 34, height: 34, borderRadius: 17, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  numText: { color: C.bg, fontWeight: '900', fontSize: 16 },
  stepTitle: { color: C.ink, fontSize: 16, fontWeight: '800', marginBottom: 3 },
  body: { color: C.sub, fontSize: 14, lineHeight: 20 },
  card: { backgroundColor: C.card, borderRadius: 16, padding: 14, gap: 12, borderWidth: 1, borderColor: C.line },
  row: { flexDirection: 'row', gap: 12, alignItems: 'flex-start' },
  tag: { width: 104, fontWeight: '900', fontSize: 13, paddingTop: 2 },
  badge: { width: 104, textAlign: 'center', fontWeight: '900', fontSize: 12, borderWidth: 1.5, borderRadius: 8, paddingVertical: 3, overflow: 'hidden' },
  note: { backgroundColor: C.card2, borderRadius: 16, padding: 14, gap: 6, marginTop: 6 },
  noteTitle: { color: C.ink, fontWeight: '800', fontSize: 15 },
  cta: { backgroundColor: C.accent, borderRadius: 16, paddingVertical: 16, alignItems: 'center', marginTop: 8 },
  ctaText: { color: C.bg, fontSize: 17, fontWeight: '900' },
});
