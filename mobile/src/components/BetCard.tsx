import React, { useState } from 'react';
import { useOddsFormat } from '@/lib/oddsFormat';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import type { BetCardData, Selection } from '@/lib/api';
import { legKey, useSlip } from '@/lib/slip';
import { C, edgeColour, kickoff, odds, pct, probColour } from '@/lib/theme';
import { RuleChips } from './rules';
import { Crest, HitBars, RoundBtn } from './ui';

function splitKey(k: string) {
  const i = k.lastIndexOf('|');
  return { market: k.slice(0, i), option: k.slice(i + 1) };
}

/** One market for one match: pick the side and line, see the numbers, add to slip. */
// memo: the list doesn't redraw every card when only a filter panel opens or closes
export const BetCard = React.memo(function BetCard({ card, showFixture = true }: { card: BetCardData; showFixture?: boolean }) {
  useOddsFormat();
  const slip = useSlip();
  const d = splitKey(card.default);
  const lineOf = (market: string) =>
    card.lines ? Number(Object.entries(card.market_for_line).find(([, m]) => m === market)?.[0]) : null;
  const [option, setOption] = useState(d.option);
  const [line, setLine] = useState<number | null>(lineOf(d.market));
  const [why, setWhy] = useState(false);

  const market = card.lines ? card.market_for_line[String(line)] : Object.values(card.market_for_line)[0];
  const sel: Selection = card.selections[`${market}|${option}`];
  const key = legKey(sel.fixture_id, sel.market, sel.selection);
  const inSlip = slip.has(key);
  const fav = slip.favourites.includes(card.id);
  const f = card.fixture;
  const li = card.lines ? card.lines.indexOf(line as number) : -1;

  return (
    <View style={st.card}>
      <View style={st.top}>
        <Crest short={f.home.short} colour={f.home.colour} size={24} />
        <Crest short={f.away.short} colour={f.away.colour} size={24} />
        <View style={{ flex: 1, marginLeft: 4 }}>
          {showFixture && <Text style={st.title} numberOfLines={1}>{f.home.short} v {f.away.short}</Text>}
          <Text style={showFixture ? st.titleSub : st.title} numberOfLines={1}>{card.title}</Text>
        </View>
        <Pressable onPress={() => slip.toggleFav(card.id)} hitSlop={8}>
          <Text style={[st.heart, fav && { color: C.red }]}>{fav ? '♥' : '♡'}</Text>
        </Pressable>
        <View style={{ alignItems: 'flex-end' }}>
          <Text style={st.price}>{odds(sel.best?.price ?? sel.fair_odds)}</Text>
          {!sel.best && <Text style={st.fairTag}>FAIR</Text>}
        </View>
      </View>

      <View style={st.mid}>
        <View style={{ flex: 1, gap: 8 }}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            <View style={st.toggle}>
              {card.options.map((o, i) => {
                const on = o.key === option;
                const p = card.selections[`${market}|${o.key}`]?.best?.price;
                return (
                  <Pressable key={o.key} onPress={() => setOption(o.key)}
                    style={[st.tog, on && st.togOn, i > 0 && { borderLeftWidth: 1, borderColor: C.line }]}>
                    <Text style={[st.togText, on && { color: C.green }]} numberOfLines={1}>
                      {o.label}{!card.lines && p ? `  ${odds(p)}` : ''}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
            {card.lines && (
              <View style={st.linePill}>
                <Text style={st.lineText}>{line} GOALS</Text>
              </View>
            )}
          </View>
          <Text style={st.meta}>{f.home.name} v {f.away.name} · {kickoff(f.date, f.time)}</Text>
        </View>
        {card.lines && (
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <RoundBtn label="−" disabled={li <= 0} onPress={() => setLine(card.lines![li - 1])} />
            <RoundBtn label="+" disabled={li >= card.lines.length - 1} onPress={() => setLine(card.lines![li + 1])} />
          </View>
        )}
      </View>

      <RuleChips tags={sel.rules} />
      <Meter c={sel.confidence} />

      <View style={st.strip}>
        <Pressable style={st.cell} onPress={() => setWhy(!why)}>
          <Text style={[st.cellTop, { color: C.accent, fontSize: 13 }]}>WHY</Text>
          <Text style={st.cellLabel}>{why ? 'hide' : 'reason'}</Text>
        </Pressable>
        <View style={st.cell}>
          <Text style={[st.cellTop, { color: probColour(sel.model_prob) }]}>{pct(sel.model_prob)}</Text>
          <Text style={st.cellLabel}>{sel.news_shift != null && Math.abs(sel.news_shift) >= 1 ? `NEWS ${sel.news_shift > 0 ? '+' : '−'}${Math.abs(sel.news_shift).toFixed(0)}` : 'MODEL'}</Text>
        </View>
        <View style={st.cell}>
          <HitBars home={sel.last5.home} away={sel.last5.away} />
          <Text style={st.cellLabel}>LAST 5</Text>
        </View>
        <View style={st.cell}>
          <Text style={[st.cellTop, { color: edgeColour(sel.edge_pct) }]}>
            {sel.edge_pct == null ? '–' : `${sel.edge_pct > 0 ? '+' : ''}${sel.edge_pct.toFixed(1)}`}
          </Text>
          <Text style={st.cellLabel}>EDGE</Text>
        </View>
        <View style={st.cell}>
          <Text style={[st.cellTop, { color: sel.hit_rate != null ? probColour(sel.hit_rate) : C.sub }]}>
            {sel.hit_rate == null ? '–' : `${Math.round(sel.hit_rate * sel.hit_n)}/${sel.hit_n}`}
          </Text>
          <Text style={st.cellLabel}>L10 HIT</Text>
        </View>
        <Pressable onPress={() => (inSlip ? slip.remove(key) : slip.add(sel, `${f.home.name} v ${f.away.name}`))}
          style={[st.cell, st.add, inSlip && st.addOn]}>
          <Text style={[st.addText, inSlip && { color: C.bg }]}>{inSlip ? 'ADDED' : 'ADD'}</Text>
        </Pressable>
      </View>

      {why && (
        <View style={st.why}>
          <Text style={st.whyText}>{sel.why}</Text>
          <Text style={st.whyMeta}>
            Model {pct(sel.model_prob, 1)} (fair {odds(sel.fair_odds)})
            {sel.best ? ` · best ${odds(sel.best.price)} at ${sel.best.title} implies ${pct(sel.implied_prob, 1)}` : ' · no bookmaker price'}
          </Text>
          {!!sel.confidence?.factors.length && (
            <Text style={st.whyMeta}>
              {sel.confidence.factors.map((f) => `${f.tone === 'for' ? '✓' : '✕'} ${f.label}`).join('   ')}
            </Text>
          )}
          {sel.news_shift != null && (
            <Text style={[st.whyMeta, { color: C.amber }]}>
              Team news moved this {sel.news_shift > 0 ? 'up' : 'down'} {Math.abs(sel.news_shift).toFixed(1)} points (stats alone: {pct(sel.stats_prob, 1)})
            </Text>
          )}
        </View>
      )}
    </View>
  );
});

const st = StyleSheet.create({
  fairTag: { color: C.sub, fontSize: 9, fontWeight: '800', letterSpacing: 0.5 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  card: { backgroundColor: C.card, borderRadius: 20, borderWidth: 1, borderColor: C.line, padding: 14, gap: 12 },
  top: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  title: { fontSize: 17, fontWeight: '800', color: C.ink },
  titleSub: { fontSize: 13, color: C.sub, fontWeight: '600', marginTop: 1 },
  heart: { fontSize: 20, color: C.sub, marginHorizontal: 6 },
  price: { fontSize: 19, fontWeight: '800', color: C.ink, minWidth: 48, textAlign: 'right' },
  mid: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  toggle: { flexDirection: 'row', borderRadius: 999, borderWidth: 1, borderColor: C.line, overflow: 'hidden', backgroundColor: C.card2 },
  tog: { paddingHorizontal: 12, paddingVertical: 9 },
  togOn: { backgroundColor: C.greenSoft },
  togText: { fontSize: 12.5, fontWeight: '800', color: C.sub },
  linePill: { borderRadius: 999, borderWidth: 1, borderColor: C.line, paddingHorizontal: 14, paddingVertical: 9, backgroundColor: C.card2 },
  lineText: { fontSize: 13, fontWeight: '800', color: C.accent, letterSpacing: 0.3 },
  meta: { fontSize: 13, color: C.faint },
  strip: { flexDirection: 'row', gap: 6 },
  cell: { flex: 1, height: 58, backgroundColor: C.card2, borderRadius: 12, alignItems: 'center', justifyContent: 'center', gap: 5 },
  cellTop: { fontSize: 16, fontWeight: '800', color: C.ink },
  cellLabel: { fontSize: 9.5, color: C.sub, fontWeight: '700', letterSpacing: 0.4 },
  add: { borderWidth: 1.5, borderColor: C.accent, backgroundColor: C.accentSoft },
  addOn: { backgroundColor: C.accent },
  addText: { fontSize: 12, fontWeight: '900', color: C.accent, letterSpacing: 0.5 },
  why: { backgroundColor: C.card2, borderRadius: 12, padding: 12, borderLeftWidth: 3, borderLeftColor: C.accent },
  whyText: { fontSize: 14, color: C.ink, lineHeight: 20 },
  whyMeta: { fontSize: 12, color: C.sub, marginTop: 6 },
});

const METER_COL = { strong: C.green, mixed: C.amber, weak: C.red } as const;
const METER_TEXT = { strong: 'Signals agree', mixed: 'Mixed signals', weak: 'Signals against' } as const;

/** How many signals agree with the pick: green dots for, red for against. Tap WHY to see them. */
function Meter({ c }: { c?: import('@/lib/api').Confidence }) {
  if (!c || (!c.for && !c.against)) return null;
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
      <View style={{ flexDirection: 'row', gap: 3 }}>
        {Array.from({ length: c.for }).map((_, i) => <View key={'f' + i} style={[st.dot, { backgroundColor: C.green }]} />)}
        {Array.from({ length: c.against }).map((_, i) => <View key={'a' + i} style={[st.dot, { backgroundColor: C.red }]} />)}
      </View>
      <Text style={{ fontSize: 12, fontWeight: '700', color: METER_COL[c.level] }}>
        {c.level === 'mixed' && !c.against ? 'Leans for' : METER_TEXT[c.level]} · {c.for} for, {c.against} against
      </Text>
    </View>
  );
}
