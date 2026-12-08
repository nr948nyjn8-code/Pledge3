import { router, useLocalSearchParams } from 'expo-router';
import { useOddsFormat } from '@/lib/oddsFormat';
import React, { useEffect, useMemo, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { RuleChips } from '@/components/rules';
import { Button, Card, H, HitBars, Pill, Sub } from '@/components/ui';
import { api, PricedLeg, PricedSlip, Verdict } from '@/lib/api';
import { SlipLeg, toLegIn, useSlip } from '@/lib/slip';
import { useScreenFocused } from '@/lib/usePoll';
import { C, edgeColour, kickoff, odds, pct, probColour, VERDICT_COLOUR } from '@/lib/theme';

export default function Slips() {
  useOddsFormat();
  const slip = useSlip();
  // Home's Build slip opens this tab with ?built=<time>: show which games it picked.
  const { built } = useLocalSearchParams<{ built?: string }>();
  const [showBuilt, setShowBuilt] = useState(false);
  useEffect(() => { if (built) setShowBuilt(true); }, [built]);
  const [priced, setPriced] = useState<PricedSlip | null>(null);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [saving, setSaving] = useState(false);
  const stakeN = Number(slip.stake) || 0;
  const sig = useMemo(() => JSON.stringify(slip.legs.map(toLegIn)), [slip.legs]);

  // while a leg is in play, re-price every 30 seconds so the live status stays fresh
  // (only while this tab is on show: tabs stay open in the background and kept polling the server)
  const focused = useScreenFocused();
  const anyLive = !!priced?.legs.some((l) => l.live && (l.live.state === 'in' || l.live.state === 'ht'));
  useEffect(() => {
    if (!anyLive || !slip.legs.length || !focused) return;
    api.price(slip.legs.map(toLegIn), stakeN || undefined).then(setPriced).catch(() => {}); // catch up on return
    const t = setInterval(() => {
      api.price(slip.legs.map(toLegIn), stakeN || undefined).then(setPriced).catch(() => {});
    }, 30000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anyLive, sig, stakeN, focused]);

  // re-price whenever the slip changes
  useEffect(() => {
    setVerdict(null);
    if (!slip.legs.length) { setPriced(null); return; }
    let live = true;
    const t = setTimeout(() => {
      api.price(slip.legs.map(toLegIn), stakeN || undefined)
        .then((r) => live && (setPriced(r), setError(null)))
        .catch((e) => live && setError(e.message));
    }, 250);
    return () => { live = false; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sig, stakeN]);

  const analyse = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.analyse(slip.legs.map(toLegIn), stakeN || undefined);
      setPriced(r);
      setVerdict(r.verdict ?? null);
    } catch (e: any) {
      setError(e?.message ?? 'Failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <ScrollView contentContainerStyle={{ padding: 12, gap: 12, paddingBottom: 48 }} keyboardShouldPersistTaps="handled">
      {slip.legs.length === 0 ? (
        <Card style={{ alignItems: 'center', paddingVertical: 28 }}>
          <Text style={st.emptyTitle}>Start a slip</Text>
          <Sub style={{ textAlign: 'center', marginBottom: 16 }}>
            Add bets from Games, or let Home build one to the odds you want. Mix match result, goals, BTTS, team goals and
            clean sheets, even several from the same game.
          </Sub>
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button title="Browse bets" onPress={() => router.push('/games')} />
            <Button title="Auto-build" tone="ghost" onPress={() => router.push('/')} />
          </View>
        </Card>
      ) : (
        <>
          {showBuilt && <BuiltCard legs={slip.legs} priced={priced} onClose={() => setShowBuilt(false)} />}
          <H right={<Pressable onPress={slip.clear}><Text style={st.clear}>Clear</Text></Pressable>}>
            {slip.legs.length === 1 ? 'Single' : `${slip.legs.length}-leg slip`}
          </H>
          {slip.legs.map((l) => (
            <LegCard key={l.key} leg={l} priced={priced?.legs.find((p) => p.fixture_id === l.fixture_id && p.market === l.market && p.selection === l.selection)}
              verdict={verdict?.picks.find((p) => p.pick_id === String(slip.legs.indexOf(l) + 1))} />
          ))}
          <Button title="+ Add more bets" tone="ghost" onPress={() => router.push('/games')} />

          {priced && <Summary p={priced} />}

          {priced && priced.bookmakers.length > 0 && (
            <Card>
              <H>Slip price by bookmaker</H>
              {priced.bookmakers.map((b, i) => (
                <View key={b.book} style={[st.bookRow, i === 0 && st.bookBest]}>
                  <Text style={st.bookName}>{b.title}{i === 0 ? '  ★ best single bookmaker' : ''}</Text>
                  <Text style={st.bookOdds}>{odds(b.odds)}</Text>
                </View>
              ))}
              <Sub style={{ marginTop: 8 }}>
                Each line is the whole slip placed at one bookmaker. Your total above uses the price you chose per leg.
                {priced.combined.same_game.length ? ' Bookmakers price same-game legs with their own builder adjustment, so their real builder price will usually be lower.' : ''}
              </Sub>
            </Card>
          )}

          <Card>
            <View style={st.stakeRow}>
              <Text style={st.sumLabel}>Stake (£)</Text>
              <TextInput value={slip.stake} onChangeText={slip.setStake} keyboardType="decimal-pad" style={st.input} />
            </View>
            {priced && (
              <View style={st.stakeRow}>
                <Text style={st.sumLabel}>Potential return</Text>
                <Text style={[st.big, { color: C.green }]}>£{(priced.combined.odds * stakeN).toFixed(2)}</Text>
              </View>
            )}
            <Button title={busy ? 'Analysing…' : 'Get AI verdict'} onPress={analyse} disabled={busy} style={{ marginTop: 10 }} />
            {saving ? (
              <View style={{ flexDirection: 'row', gap: 8, marginTop: 10 }}>
                <TextInput value={name} onChangeText={setName} placeholder="Name this slip" placeholderTextColor={C.faint} style={[st.input, { flex: 1, textAlign: 'left' }]} />
                <Button title="Save" onPress={() => { slip.save(name || `Slip ${new Date().toLocaleDateString('en-GB')}`); setSaving(false); setName(''); }} />
              </View>
            ) : (
              <Button title="Save slip" tone="ghost" onPress={() => setSaving(true)} style={{ marginTop: 10 }} />
            )}
            {error && <Text style={st.error}>{error}</Text>}
          </Card>

          {verdict && <VerdictCard v={verdict} legs={slip.legs} priced={priced} />}
        </>
      )}

      {slip.saved.length > 0 && (
        <Card>
          <H>Saved slips</H>
          {slip.saved.map((s) => (
            <View key={s.id} style={st.savedRow}>
              <View style={{ flex: 1 }}>
                <Text style={st.savedName}>{s.name}</Text>
                <Sub>{s.legs.length} legs · {new Date(s.created).toLocaleDateString('en-GB')} · {s.legs.map((l) => l.label).join(', ').slice(0, 60)}</Sub>
              </View>
              <Pressable onPress={() => slip.load(s.id)} style={st.smallBtn}><Text style={st.smallBtnText}>Load</Text></Pressable>
              <Pressable onPress={() => slip.deleteSaved(s.id)} hitSlop={8}><Text style={[st.smallBtnText, { color: C.red }]}>✕</Text></Pressable>
            </View>
          ))}
        </Card>
      )}

      <Sub style={{ textAlign: 'center' }}>Analysis, not advice. Only stake what you can afford to lose. BeGambleAware.org</Sub>
    </ScrollView>
  );
}

function LegCard({ leg, priced, verdict }: { leg: SlipLeg; priced?: PricedLeg; verdict?: Verdict['picks'][number] }) {
  useOddsFormat();
  const slip = useSlip();
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState(false);
  const [custom, setCustom] = useState(leg.odds ? String(leg.odds) : '');
  const books = priced ? Object.entries(priced.prices).sort((a, b) => b[1] - a[1]) : [];

  return (
    <Card style={{ padding: 14, gap: 10 }}>
      <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10 }}>
        <View style={{ flex: 1 }}>
          <Text style={st.legMatch}>{leg.match}{priced?.date ? `  ·  ${kickoff(priced.date)}` : ''}</Text>
          <Text style={st.legLabel}>{leg.label}</Text>
          <Text style={st.legMeta}>{leg.market_name}</Text>
        </View>
        <Text style={st.legOdds}>{odds(priced?.odds)}</Text>
      </View>

      {priced?.live && <LiveLine l={priced.live} />}
      <RuleChips tags={priced?.rules} />

      {priced && (
        <View style={st.strip}>
          <Stat top={pct(priced.model_prob)} label="MODEL" colour={probColour(priced.model_prob)} />
          <Stat top={pct(priced.implied_prob)} label="IMPLIED" />
          <Stat top={`${priced.edge_pct > 0 ? '+' : ''}${priced.edge_pct.toFixed(1)}`} label="EDGE" colour={edgeColour(priced.edge_pct)} />
          <View style={st.cell}><HitBars home={priced.last5.home} away={priced.last5.away} /><Text style={st.cellLabel}>LAST 5</Text></View>
        </View>
      )}

      <View style={st.legActions}>
        <Pressable onPress={() => setOpen(!open)}>
          <Text style={st.link}>{leg.odds ? `Custom ${leg.odds}` : priced?.bookmaker_title ?? 'Bookmaker'} ▾</Text>
        </Pressable>
        <View style={{ flexDirection: 'row', gap: 16 }}>
          <Pressable onPress={() => setWhy(!why)}><Text style={st.link}>{why ? 'Hide why' : 'Why?'}</Text></Pressable>
          <Pressable onPress={() => slip.remove(leg.key)}><Text style={[st.link, { color: C.red }]}>Remove</Text></Pressable>
        </View>
      </View>

      {open && (
        <View style={{ gap: 4 }}>
          <Pressable onPress={() => { slip.update(leg.key, { bookmaker: null, odds: null }); setOpen(false); }}
            style={[st.book, !leg.bookmaker && !leg.odds && st.bookOn]}>
            <Text style={st.bookName}>Best available</Text>
            <Text style={st.bookPrice}>{odds(books[0]?.[1])}</Text>
          </Pressable>
          {books.map(([bk, pr]) => (
            <Pressable key={bk} onPress={() => { slip.update(leg.key, { bookmaker: bk, odds: null }); setOpen(false); }}
              style={[st.book, leg.bookmaker === bk && !leg.odds && st.bookOn]}>
              <Text style={st.bookName}>{priced?.book_titles[bk] ?? bk}</Text>
              <Text style={st.bookPrice}>{odds(pr)}</Text>
            </Pressable>
          ))}
          <View style={[st.book, { alignItems: 'center' }]}>
            <Text style={st.bookName}>My own price</Text>
            <TextInput value={custom} onChangeText={setCustom} keyboardType="decimal-pad" placeholder="e.g. 2.10" placeholderTextColor={C.faint}
              onEndEditing={() => { const v = Number(custom); if (v > 1) slip.update(leg.key, { odds: v }); }}
              onSubmitEditing={() => { const v = Number(custom); if (v > 1) { slip.update(leg.key, { odds: v }); setOpen(false); } }}
              style={[st.input, { width: 90, paddingVertical: 4 }]} />
          </View>
          {!books.length && <Sub>No bookmaker quotes this market yet; using the model's fair price.</Sub>}
        </View>
      )}

      {why && priced && <Text style={st.why}>{priced.why}</Text>}

      {verdict && (
        <View style={[st.pv, { borderLeftColor: VERDICT_COLOUR[verdict.verdict] }]}>
          <Text style={[st.pvTitle, { color: VERDICT_COLOUR[verdict.verdict] }]}>{verdict.verdict.toUpperCase()} · {verdict.confidence}% confidence</Text>
          <Text style={st.pvText}>{verdict.reasoning}</Text>
        </View>
      )}
    </Card>
  );
}

function LiveLine({ l }: { l: NonNullable<PricedLeg['live']> }) {
  const sc = `${l.score.home ?? 0}-${l.score.away ?? 0}`;
  if (l.result) {
    const won = l.result === 'won';
    return (
      <View style={[st.live, { borderColor: won ? C.green : C.red, backgroundColor: won ? C.greenSoft : C.redSoft }]}>
        <Text style={[st.liveText, { color: won ? C.green : C.red }]}>
          {won ? '✓ Landed' : '✕ Lost'} · {l.state === 'post' ? `FT ${sc}` : `${l.clock ?? ''} ${sc}`}
        </Text>
      </View>
    );
  }
  const tag = l.state === 'ht' ? 'HT' : l.state === 'in' ? `LIVE ${l.clock ?? ''}` : '';
  return (
    <View style={[st.live, { borderColor: C.red }]}>
      <Text style={[st.liveText, { color: C.red }]}>{tag} · {sc}</Text>
      <Text style={st.liveText}>Chance now <Text style={{ color: probColour(l.prob_now) }}>{pct(l.prob_now)}</Text></Text>
    </View>
  );
}

function Stat({ top, label, colour = C.ink }: { top: string; label: string; colour?: string }) {
  return (
    <View style={st.cell}>
      <Text style={[st.cellTop, { color: colour }]}>{top}</Text>
      <Text style={st.cellLabel}>{label}</Text>
    </View>
  );
}

function Summary({ p }: { p: PricedSlip }) {
  useOddsFormat();
  const c = p.combined;
  return (
    <Card>
      <View style={st.sumHead}>
        <View>
          <Text style={st.sumLabel}>Total odds</Text>
          <Text style={st.huge}>{odds(c.odds)}</Text>
        </View>
        <View style={{ alignItems: 'flex-end' }}>
          <Text style={st.sumLabel}>Model chance</Text>
          <Text style={[st.huge, { color: probColour(c.model_prob) }]}>{pct(c.model_prob, 1)}</Text>
        </View>
      </View>
      <View style={st.strip}>
        <Stat top={pct(c.implied_prob, 1)} label="BOOK CHANCE" />
        <Stat top={odds(c.fair_odds)} label="FAIR ODDS" />
        <Stat top={`${c.edge_pct > 0 ? '+' : ''}${c.edge_pct.toFixed(1)}`} label="EDGE PTS" colour={edgeColour(c.edge_pct)} />
        <Stat top={`${c.expected_value > 0 ? '+' : ''}${Math.round(c.expected_value * 100)}%`} label="EXP. RETURN" colour={c.expected_value >= 0 ? C.green : C.red} />
      </View>
      {c.live_prob != null && (
        <View style={[st.live, { borderColor: C.red, marginTop: 10 }]}>
          <Text style={[st.liveText, { color: C.red }]}>LIVE</Text>
          <Text style={st.liveText}>Chance the slip lands from here <Text style={{ color: probColour(c.live_prob) }}>{pct(c.live_prob, 1)}</Text></Text>
        </View>
      )}
      {c.same_game.map((g) => (
        <Sub key={g.match} style={{ marginTop: 10 }}>
          Same game ({g.match}, {g.legs} legs): these legs move together, so their real joint chance is {pct(g.joint_prob, 1)} rather than {pct(g.naive_prob, 1)} if they were independent. The model chance above already uses the joint figure.
        </Sub>
      ))}
      <View style={{ flexDirection: 'row', marginTop: 10 }}>
        <Pill text={p.odds_source === 'live' ? 'Live odds' : p.odds_source === 'none' ? 'No odds: model fair prices' : 'Demo odds'} colour={p.odds_source === 'live' ? C.green : C.amber} soft={p.odds_source === 'live' ? C.greenSoft : C.amberSoft} />
      </View>
    </Card>
  );
}

const VERDICT_WORD: Record<string, string> = { back: 'BACK IT', lean: 'MAYBE', avoid: 'AVOID' };

function pickFor(legs: SlipLeg[], priced: PricedSlip | null, i: number) {
  const l = legs[i];
  const p = priced?.legs.find((x) => x.fixture_id === l?.fixture_id && x.market === l?.market && x.selection === l?.selection);
  return { l, p };
}

/** After Build slip: a plain list of the games it chose. */
function BuiltCard({ legs, priced, onClose }: { legs: SlipLeg[]; priced: PricedSlip | null; onClose: () => void }) {
  useOddsFormat();
  return (
    <Card style={{ borderColor: C.accentLine, borderWidth: 1.5, backgroundColor: C.accentSoft }}>
      <Text style={st.builtTitle}>Built for you: {legs.length} {legs.length === 1 ? 'game' : 'games'}</Text>
      {legs.map((l, i) => {
        const p = pickFor(legs, priced, i).p;
        return (
          <View key={l.key} style={st.builtRow}>
            <Text style={st.builtNum}>{i + 1}</Text>
            <View style={{ flex: 1 }}>
              <Text style={st.builtMatch}>{l.match}</Text>
              <Text style={st.builtPick}>
                {l.label}{p ? `  @ ${odds(p.odds)}` : ''}{p?.date ? `  ·  ${kickoff(p.date)}` : ''}
              </Text>
            </View>
          </View>
        );
      })}
      {priced && (
        <Text style={st.builtTotal}>
          All {legs.length} must win. Total odds {odds(priced.combined.odds)}, so £10 returns £{(10 * priced.combined.odds).toFixed(2)}.
        </Text>
      )}
      <Pressable onPress={onClose}><Text style={[st.link, { marginTop: 10 }]}>Got it</Text></Pressable>
    </Card>
  );
}

function VerdictCard({ v, legs, priced }: { v: Verdict; legs: SlipLeg[]; priced: PricedSlip | null }) {
  useOddsFormat();
  const col = VERDICT_COLOUR[v.overall_verdict];
  return (
    <Card style={{ borderColor: col, borderWidth: 1.5 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <View style={[st.verdictPill, { backgroundColor: col }]}><Text style={st.verdictPillText}>{VERDICT_WORD[v.overall_verdict]}</Text></View>
        <Pill text={v.source === 'claude' ? 'Claude analysis' : 'Model analysis'} colour={v.source === 'claude' ? C.green : C.sub} soft={v.source === 'claude' ? C.greenSoft : C.card2} />
      </View>
      <Text style={st.headline}>{v.headline}</Text>
      <View style={st.meter}><View style={[st.meterFill, { width: `${Math.min(100, v.overall_confidence)}%`, backgroundColor: col }]} /></View>
      <Sub style={{ marginBottom: 10 }}>Confidence {v.overall_confidence}%</Sub>
      <Text style={st.body}>{v.summary}</Text>

      <Text style={[st.riskTitle, { marginTop: 14 }]}>Game by game</Text>
      {legs.map((l, i) => {
        const pv = v.picks.find((x) => x.pick_id === String(i + 1));
        const p = pickFor(legs, priced, i).p;
        const c = pv ? VERDICT_COLOUR[pv.verdict] : C.sub;
        return (
          <View key={l.key} style={[st.gbg, { borderLeftColor: c }]}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
              <Text style={st.gbgMatch}>{i + 1}. {l.match}</Text>
              {pv && <Text style={[st.gbgVerdict, { color: c }]}>{VERDICT_WORD[pv.verdict]}</Text>}
            </View>
            <Text style={st.gbgPick}>{l.label}{p ? `  @ ${odds(p.odds)}` : ''}</Text>
            {pv && <Text style={st.body}>{pv.reasoning}</Text>}
          </View>
        );
      })}

      {v.risks.length > 0 && (
        <View style={{ marginTop: 12 }}>
          <Text style={st.riskTitle}>Things to watch</Text>
          {v.risks.map((x) => <Text key={x} style={st.body}>• {x}</Text>)}
        </View>
      )}
      {v.error && <Sub style={{ marginTop: 8 }}>AI unavailable right now, so this is the model's own analysis.</Sub>}
    </Card>
  );
}

const st = StyleSheet.create({
  builtTitle: { color: C.accent, fontSize: 18, fontWeight: '900', marginBottom: 6 },
  builtRow: { flexDirection: 'row', gap: 10, paddingVertical: 7, alignItems: 'flex-start' },
  builtNum: { width: 24, height: 24, borderRadius: 12, backgroundColor: C.accent, color: C.bg, textAlign: 'center', lineHeight: 24, fontWeight: '900', overflow: 'hidden' },
  builtMatch: { color: C.ink, fontSize: 15, fontWeight: '800' },
  builtPick: { color: C.sub, fontSize: 14, marginTop: 1 },
  builtTotal: { color: C.ink, fontSize: 14, marginTop: 8, lineHeight: 20 },
  gbg: { borderLeftWidth: 3, paddingLeft: 10, paddingVertical: 4, marginTop: 10, gap: 3 },
  gbgMatch: { color: C.ink, fontSize: 15, fontWeight: '800', flex: 1 },
  gbgVerdict: { fontSize: 12, fontWeight: '900', letterSpacing: 0.8 },
  gbgPick: { color: C.accent, fontSize: 14, fontWeight: '700' },
  live: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', borderWidth: 1, borderRadius: 10, paddingHorizontal: 10, paddingVertical: 7 },
  liveText: { color: C.ink, fontSize: 12.5, fontWeight: '800' },
  emptyTitle: { fontSize: 20, fontWeight: '800', color: C.ink, marginBottom: 8 },
  clear: { color: C.red, fontWeight: '700' },
  legMatch: { fontSize: 13, fontWeight: '800', color: C.accent, marginBottom: 3, letterSpacing: 0.2 },
  legLabel: { fontSize: 17, fontWeight: '800', color: C.ink },
  legMeta: { fontSize: 12.5, color: C.sub, marginTop: 2 },
  legOdds: { fontSize: 20, fontWeight: '800', color: C.ink },
  legActions: { flexDirection: 'row', justifyContent: 'space-between' },
  link: { color: C.accent, fontWeight: '700', fontSize: 13 },
  strip: { flexDirection: 'row', gap: 6, marginTop: 4 },
  cell: { flex: 1, height: 52, backgroundColor: C.card2, borderRadius: 10, alignItems: 'center', justifyContent: 'center', gap: 4 },
  cellTop: { fontSize: 15, fontWeight: '800', color: C.ink },
  cellLabel: { fontSize: 9, color: C.sub, fontWeight: '700', letterSpacing: 0.4 },
  book: { flexDirection: 'row', justifyContent: 'space-between', padding: 10, borderRadius: 10, backgroundColor: C.card2 },
  bookOn: { backgroundColor: C.accentSoft, borderWidth: 1, borderColor: C.accentLine },
  bookName: { fontSize: 13.5, color: C.ink },
  bookPrice: { fontSize: 13.5, fontWeight: '800', color: C.ink },
  why: { fontSize: 13.5, color: C.ink, lineHeight: 19, backgroundColor: C.card2, padding: 10, borderRadius: 10, borderLeftWidth: 3, borderLeftColor: C.accent },
  pv: { borderLeftWidth: 3, paddingLeft: 10 },
  pvTitle: { fontSize: 12, fontWeight: '800' },
  pvText: { fontSize: 13, color: C.ink, lineHeight: 19, marginTop: 2 },
  bookRow: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 9, paddingHorizontal: 10, borderRadius: 10 },
  bookBest: { backgroundColor: C.amberSoft },
  bookOdds: { fontSize: 15, fontWeight: '800', color: C.ink },
  sumHead: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 10 },
  sumLabel: { fontSize: 13, color: C.sub, fontWeight: '600' },
  huge: { fontSize: 30, fontWeight: '900', color: C.ink },
  big: { fontSize: 18, fontWeight: '800', color: C.ink },
  stakeRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 6 },
  input: { borderWidth: 1, borderColor: C.line, borderRadius: 10, paddingHorizontal: 10, paddingVertical: 8, width: 100, textAlign: 'right', fontSize: 15, fontWeight: '700', color: C.ink, backgroundColor: C.card2 },
  error: { color: C.red, marginTop: 8 },
  savedRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, borderBottomWidth: 1, borderColor: C.line },
  savedName: { fontSize: 15, fontWeight: '700', color: C.ink },
  smallBtn: { borderWidth: 1, borderColor: C.accentLine, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 6 },
  smallBtnText: { color: C.accent, fontWeight: '800', fontSize: 13 },
  verdictPill: { borderRadius: 8, paddingHorizontal: 12, paddingVertical: 6 },
  verdictPillText: { color: C.bg, fontWeight: '900', letterSpacing: 1 },
  headline: { fontSize: 17, fontWeight: '800', color: C.ink, marginTop: 12 },
  meter: { height: 8, backgroundColor: C.card2, borderRadius: 4, marginTop: 10, marginBottom: 4, overflow: 'hidden' },
  meterFill: { height: 8 },
  body: { fontSize: 14, color: C.ink, lineHeight: 21 },
  riskTitle: { fontSize: 12, fontWeight: '800', color: C.sub, textTransform: 'uppercase', marginBottom: 4 },
});
