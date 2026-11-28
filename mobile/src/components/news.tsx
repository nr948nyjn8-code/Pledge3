import React, { useState } from 'react';
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';
import { Button, Card, H, Sub } from '@/components/ui';
import { api, Absence, AiNews, Fatigue, MatchContext, MatchDetail, MatchNews } from '@/lib/api';
import { C, pct } from '@/lib/theme';

const LEVEL_COL = { big: C.red, medium: C.amber, small: C.sub } as const;
const TONE_COL = { supports: C.green, against: C.amber, info: C.sub } as const;
const EFFECT: Record<string, string> = {
  helps_home: 'helps home', helps_away: 'helps away', more_goals: 'more goals', fewer_goals: 'fewer goals', unclear: 'unclear',
};

/** The match's real-life context: who's missing, this week's headlines, and what it did to the numbers. */
export function NewsTab({ m }: { m: MatchDetail }) {
  const [n, setN] = useState<MatchNews | undefined>(m.news);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!n || !n.enabled) return <Card><Sub>Team news is switched off on the server.</Sub></Card>;
  const name = { home: m.home.name, away: m.away.name };
  const colour = { home: m.home.colour, away: m.away.colour };

  const readAi = async (force = false) => {
    setBusy(true); setErr(null);
    try { setN(await api.newsAi(m.fixture.id, force)); } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };

  return (
    <>
      <Card style={{ borderColor: C.accentLine, gap: 10 }}>
        <H>This week's news</H>
        {n.flags.length ? n.flags.map((f, i) => (
          <View key={i} style={{ flexDirection: 'row', gap: 10 }}>
            <View style={[st.bar, { backgroundColor: colour[f.side] }]} />
            <Text style={[st.text, { flex: 1 }]}>
              <Text style={{ color: LEVEL_COL[f.level], fontWeight: '800' }}>{f.level === 'big' ? 'BIG  ' : f.level === 'medium' ? 'MATTERS  ' : ''}</Text>
              {f.text}
            </Text>
          </View>
        )) : <Sub>No team news that matters for this game{n.sources.fpl ? '' : ' (the injury feed could not be reached)'}.</Sub>}
        <Moved n={n} />
      </Card>

      {n.context && <Matchday cx={n.context} />}

      <Card style={{ gap: 10 }}>
        <H>AI news reader</H>
        {n.ai ? <AiRead ai={n.ai} /> : (
          <Sub>{n.ai_available
            ? 'Claude searches the web for the latest team news on this game (confirmed injuries, line-ups, manager news, rotation, motivation) and says where it backs up or argues against your rules.'
            : 'Add ANTHROPIC_API_KEY on the server to let Claude read the latest news on this game.'}</Sub>
        )}
        {n.ai_available && (
          <Button title={busy ? 'Reading the news…' : n.ai ? 'Read again' : 'Read the latest news'} disabled={busy}
            tone={n.ai ? 'ghost' : 'primary'} onPress={() => readAi(!!n.ai)} />
        )}
        {err && <Text style={[st.text, { color: C.red }]}>{err}</Text>}
      </Card>

      {(['home', 'away'] as const).map((s) => (
        <Card key={s} style={{ gap: 10 }}>
          <H>{name[s]}</H>
          {n.fatigue?.[s] && <Legs f={n.fatigue[s]} />}
          <Text style={st.label}>WHO'S MISSING</Text>
          {n.availability[s].absences.length
            ? n.availability[s].absences.map((a) => <AbsenceRow key={a.player} a={a} />)
            : <Sub>{n.availability[s].known ? 'Nobody who matters is listed as out or doubtful.' : 'No injury data for this team.'}</Sub>}
          {n.headlines[s] && (
            <>
              <Text style={[st.label, { marginTop: 6 }]}>HEADLINES</Text>
              {n.headlines[s]!.length ? n.headlines[s]!.slice(0, 8).map((h) => (
                <Pressable key={h.link || h.title} onPress={() => h.link && Linking.openURL(h.link)}>
                  <Text style={st.text}>{h.title}</Text>
                  <Text style={st.meta}>
                    {h.source}{h.date ? ` · ${h.age_days === 0 ? 'today' : `${h.age_days}d ago`}` : ''}
                    {h.tags.length ? ` · ${h.tags.join(', ').replace('_', '-')}` : ''}
                  </Text>
                </Pressable>
              )) : <Sub>No headlines this week{n.sources.headlines_error ? ' (feeds could not be reached)' : ''}.</Sub>}
            </>
          )}
        </Card>
      ))}

      <Card style={{ gap: 6 }}>
        <H>How news is used</H>
        <Sub>
          Injuries and suspensions come from the Fantasy Premier League feed (free, updated by the league through the
          week). Each absence counts by how much that player matters this season: a missing scorer or creator cuts his
          team's expected goals (a backup covers about half), a missing keeper or regular defenders add to the
          other side's. Older injuries count less because recent results already show them. The nudges are capped
          (at most 20% down, 12% up) and are estimates: there is no free record of past absences to backtest them.
        </Sub>
        <Sub>Champions League, Europa League, Conference League, FA Cup and League Cup games: the app reads who played
          (ESPN line-ups) and counts the regulars on a full shift. If most played 70+ minutes 3 days or fewer
          before, their goals go down 3% and the opponent's up 2%, on top of the model's own rest effect. If the
          manager rested most of them, the first team counts as fresh. A big game straight after is flagged as a
          rotation risk.</Sub>
        <Sub>On matchday, once the official line-ups are out (about an hour before kick-off), a regular left out counts as
          missing and anyone named in the XI counts as playing, so the chances re-score. Strong wind at the ground
          (40+ km/h) takes 3% off both sides' goals. Derbies, dead rubbers, a manager under pressure, the referee's
          card record and big price moves are shown for you to weigh; they don't change the numbers.</Sub>
        <Sub>Your rules still fire on the stats alone. News only adds notes saying where it backs a rule up or argues
          against it, and fires two of your items automatically: missing main striker and new-manager lift.</Sub>
        <Text style={st.meta}>
          Injury feed: {n.sources.fpl ? `updated ${n.sources.fpl_updated?.replace('T', ' ')}` : n.sources.fpl_error ?? 'unavailable'}
          {n.sources.headlines_error ? ` · ${n.sources.headlines_error}` : ''}
        </Text>
      </Card>
    </>
  );
}

function Moved({ n }: { n: MatchNews }) {
  if (!n.adjust.applied) {
    return n.adjust.note ? <Text style={st.meta}>{n.adjust.note}</Text> : null;
  }
  if (!n.moved.length) return <Text style={st.meta}>Team news doesn't change the model's numbers for this game.</Text>;
  return (
    <View style={{ gap: 4, marginTop: 4 }}>
      <Text style={st.label}>WHAT IT DID TO THE NUMBERS</Text>
      <Text style={st.meta}>Expected goals {n.adjust.xg_stats.home.toFixed(2)} - {n.adjust.xg_stats.away.toFixed(2)} on stats alone, {n.adjust.xg.home.toFixed(2)} - {n.adjust.xg.away.toFixed(2)} with the news</Text>
      {n.moved.map((x) => {
        const d = 100 * (x.with_news - x.stats);
        return (
          <View key={x.market + x.selection} style={st.row}>
            <Text style={[st.text, { flex: 1 }]}>{x.label}</Text>
            <Text style={st.meta}>{pct(x.stats)} → </Text>
            <Text style={[st.text, { fontWeight: '800', color: d > 0 ? C.green : C.red }]}>{pct(x.with_news)}</Text>
          </View>
        );
      })}
    </View>
  );
}

/** Weather at the ground, the referee (on matchday) and market moves. */
function Matchday({ cx }: { cx: MatchContext }) {
  const w = cx.weather, r = cx.referee, mk = cx.market;
  if (!w && !r && !mk?.tracked) return null;
  return (
    <Card style={{ gap: 8 }}>
      <H>Matchday</H>
      {w && (
        <View>
          <Text style={st.label}>WEATHER AT KICK-OFF</Text>
          <Text style={st.text}>{w.sky || 'Forecast'}{w.temp != null ? `, ${Math.round(w.temp)}°C` : ''} · wind {w.wind} km/h (gusts {w.gusts}){w.rain_mm ? ` · rain ${w.rain_mm} mm` : ''}</Text>
          {w.notes.map((x) => <Text key={x} style={[st.meta, { color: w.goals_mult < 1 ? C.amber : C.sub }]}>{x}{w.goals_mult < 1 ? ` (goals ${Math.round(100 * (w.goals_mult - 1))}%)` : ''}</Text>)}
        </View>
      )}
      <View>
        <Text style={st.label}>REFEREE</Text>
        {r ? (r.known
          ? <Text style={st.text}>{r.name}: {r.cards} cards, {r.fouls} fouls, {r.goals} goals a game ({r.n} games){r.league ? ` · league ${r.league.cards} cards` : ''}{r.style && r.style !== 'average' ? ` · ${r.style}` : ''}</Text>
          : <Text style={st.text}>{r.name} (no Premier League record since 2019)</Text>)
          : <Text style={st.meta}>Shown on matchday, once the referee is listed.</Text>}
      </View>
      {mk?.tracked && (
        <View>
          <Text style={st.label}>MARKET</Text>
          {!mk.moves.length && !mk.outliers.length && <Text style={st.meta}>No big price moves since the server started watching.</Text>}
          {mk.moves.map((m) => (
            <Text key={m.market + m.selection} style={[st.text, { color: m.move_pts > 0 ? C.green : C.red }]}>
              {m.market} {m.selection}: {m.from_odds} → {m.to_odds} ({m.move_pts > 0 ? '+' : ''}{m.move_pts} pts)
            </Text>
          ))}
          {mk.outliers.map((o) => (
            <Text key={o.market + o.selection + o.book} style={st.meta}>
              {o.book} has {o.market} {o.selection} at {o.price} vs about {o.others_odds} elsewhere: an outlier price.
            </Text>
          ))}
        </View>
      )}
    </Card>
  );
}

const LEVEL_TEXT: Record<Fatigue['level'], [string, string]> = {
  heavy: ['HEAVY LEGS', C.red], rotated: ['ROTATED, FRESH', C.green], normal: ['SHORT REST', C.amber],
  rested_enough: ['RESTED ENOUGH', C.sub], unknown: ['LINE-UPS NOT IN YET', C.sub], none: ['', C.sub],
};

/** Midweek cup/European game: who played the full game, who was rested, and the next big game. */
function Legs({ f }: { f: Fatigue }) {
  if (!f.last && !f.next) {
    if (!f.recent && !f.upcoming) return (
      <View style={{ gap: 4, marginBottom: 6 }}>
        <Text style={st.label}>EUROPE AND CUPS</Text>
        <Text style={st.meta}>No cup or European games in the two weeks either side.</Text>
      </View>
    );
    const r = f.recent, u = f.upcoming;
    return (
      <View style={{ gap: 4, marginBottom: 6 }}>
        <Text style={st.label}>EUROPE AND CUPS</Text>
        {r && <Text style={st.text}>Last: {r.comp} {r.venue === 'H' ? 'v' : 'at'} {r.opp}{r.score && r.score.home != null ? ` ${r.venue === 'H' ? `${r.score.home}-${r.score.away}` : `${r.score.away}-${r.score.home}`}` : ''} · {r.days} days before</Text>}
        {u && <Text style={st.text}>Next: {u.comp} {u.venue === 'H' ? 'v' : 'at'} {u.opp} · {u.days} days after</Text>}
        <Text style={st.meta}>Far enough apart that it shouldn't tire them for this game.</Text>
      </View>
    );
  }
  const [lvl, col] = LEVEL_TEXT[f.level];
  const sc = f.last?.score;
  const res = sc && sc.home != null && sc.away != null
    ? (() => { const [us, them] = f.last!.venue === 'H' ? [sc.home!, sc.away!] : [sc.away!, sc.home!]; return ` ${us > them ? 'W' : us < them ? 'L' : 'D'} ${us}-${them}`; })()
    : '';
  return (
    <View style={{ gap: 4, marginBottom: 6 }}>
      <Text style={st.label}>EUROPE AND CUPS</Text>
      {f.last && (
        <>
          <View style={st.row}>
            <Text style={[st.text, { flex: 1 }]}>
              {f.last.comp} {f.last.venue === 'H' ? 'v' : 'at'} {f.last.opp}{res} · {f.last.days} days before
            </Text>
            {!!lvl && <Text style={[st.tag, { color: col, borderColor: col }]}>{lvl}</Text>}
          </View>
          {!!f.heavy.length && <Text style={st.meta}>Played 70+ min: {f.heavy.map((h) => `${h.player} ${h.minutes}'`).join(', ')}</Text>}
          {!!f.rested.length && <Text style={st.meta}>Rested: {f.rested.map((h) => `${h.player}${h.minutes ? ` ${h.minutes}'` : ''}`).join(', ')}</Text>}
          {f.level === 'heavy' && <Text style={[st.meta, { color: C.amber }]}>May be rested here: {f.rotation_risk.slice(0, 6).join(', ')}</Text>}
        </>
      )}
      {f.next && (
        <Text style={[st.meta, { color: C.amber }]}>
          Next: {f.next.comp} v {f.next.opp} in {f.next.days} days, so the manager may rotate for this one.
        </Text>
      )}
    </View>
  );
}

function AbsenceRow({ a }: { a: Absence }) {
  const col = a.out_prob >= 0.75 ? C.red : a.out_prob >= 0.5 ? C.amber : C.sub;
  const imp = [
    a.impact.own_goals_pct ? `own goals ${a.impact.own_goals_pct.toFixed(1)}%` : '',
    a.impact.opp_goals_pct ? `opponent +${a.impact.opp_goals_pct.toFixed(1)}%` : '',
  ].filter(Boolean).join(', ');
  return (
    <View style={{ gap: 2 }}>
      <View style={st.row}>
        <Text style={[st.text, { fontWeight: '700', flex: 1 }]}>{a.player} <Text style={st.meta}>{a.pos} · {a.role}</Text></Text>
        <Text style={[st.tag, { color: col, borderColor: col }]}>
          {a.status === 'doubtful' && a.chance != null ? `${a.chance}% to play` : a.status.toUpperCase()}
        </Text>
      </View>
      {!!a.news && <Text style={st.meta}>{a.news}</Text>}
      <Text style={st.meta}>
        {a.goals} goals, {a.assists} assists · {Math.round(100 * a.attack_share)}% of the attack · starts {Math.round(100 * a.starts_share)}%
        {imp ? ` · ${imp}` : ''}{a.weight_note ? ` · ${a.weight_note}` : ''}
      </Text>
    </View>
  );
}

function AiRead({ ai }: { ai: AiNews }) {
  return (
    <View style={{ gap: 8 }}>
      <Text style={[st.text, { fontWeight: '700' }]}>{ai.headline}</Text>
      {ai.factors.map((f, i) => (
        <View key={i}>
          <Text style={st.text}>
            <Text style={{ color: f.size === 'big' ? C.red : f.size === 'medium' ? C.amber : C.sub, fontWeight: '800' }}>
              {f.size.toUpperCase()} · {EFFECT[f.effect] ?? f.effect}  </Text>
            {f.text}
          </Text>
          <Text style={st.meta}>{f.source}{f.date && f.date !== 'unknown' ? ` · ${f.date}` : ''}</Text>
        </View>
      ))}
      {ai.rule_checks.map((r, i) => (
        <Text key={'r' + i} style={[st.text, { color: TONE_COL[r.tone] }]}>
          <Text style={{ fontWeight: '800' }}>{r.rule}: </Text>{r.text}
        </Text>
      ))}
      <Text style={st.meta}>{ai.confidence_note} Read {ai.read_at.replace('T', ' ')}.</Text>
      {ai.sources.slice(0, 5).map((s) => (
        <Pressable key={s.url} onPress={() => Linking.openURL(s.url)}>
          <Text style={[st.meta, { color: C.blue }]} numberOfLines={1}>{s.title}</Text>
        </Pressable>
      ))}
    </View>
  );
}

const st = StyleSheet.create({
  bar: { width: 3, borderRadius: 2 },
  text: { fontSize: 14, color: C.ink, lineHeight: 20 },
  meta: { fontSize: 12, color: C.sub, lineHeight: 17 },
  label: { fontSize: 11, color: C.faint, fontWeight: '800', letterSpacing: 0.6 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  tag: { fontSize: 10, fontWeight: '800', borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2, overflow: 'hidden' },
});
