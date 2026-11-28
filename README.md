# PL Edge: Premier League betting helper (v4)

A phone app (Expo / React Native) plus a small Python server that does the data, the maths and the AI.

- **Home:** pick a target slip price on the slider and a number of legs, then *Build slip* makes one for you
  (one leg per match, favouring the model's best value). Or start from a game or a market.
- **Games:** a feed of bet cards. Filter by game, market group, minimum model chance; sort by most likely, best
  value, biggest odds or kick-off. Each card has the side toggle, a line picker (+/-) for goals markets, model
  chance, last 5 hits for both teams, edge vs the best price, last-10 hit rate, and a one-line **Why**.
- **Match page:** *Why* tab explains the model's view in plain words (team strength, home advantage, style
  matchup, season phase, form, head to head, cautions), plus Bets, Form chart, Patterns and H2H tabs.
- **My Slips (your own builder):** pick the bookmaker per leg or type your own price, see total odds, model
  chance (same-game legs are priced jointly, not multiplied), fair odds, edge, expected return, the whole slip
  priced at every bookmaker, an AI verdict, and save slips by name.
- **Live games:** a Live tab with today's games: score, clock, scorers, red cards, and the model's win chances
  now vs before kick-off, plus the chance of who scores next. Tap a game for every market's chance now, a
  "why the chances moved" list, team stats, a timeline and line-ups. Slip legs show *Live*, *Landed* or *Lost*
  and the slip shows its chance of landing from here. The match page shows a live banner when the game is on.
- **Live odds:** with an Odds API key, prices are live from UK bookmakers (match result, totals, BTTS, double
  chance, alternate totals, team totals). Without one the app says *Demo odds*.

## Real-life news (the "trader reading the news" layer)

Stats-only apps miss what happened this week. PL Edge reads the news on top of the stats and your rules:

- **Injuries and suspensions** from the Fantasy Premier League feed (free, no key, updated by the league through
  the week): who is out or doubtful, their chance of playing and why. Each absence is weighed by how much that
  player matters this season (share of the team's expected goals and assists, share of starts).
- **Headlines** from BBC Sport team feeds and Google News (free, no key), tagged: manager change, injury,
  suspension, return, off-field trouble.
- **Europe and cup fatigue**: for Champions League, Europa League, Conference League, FA Cup and League Cup games,
  the app reads who actually played (ESPN line-ups and substitutions). If most regulars played 70+ minutes 3 days or
  fewer before, it flags heavy legs and who may be rested (their goals -3%, opponent +2%, on top of the model's rest
  effect). If the manager rotated midweek, the first team counts as fresh. A big game straight after is flagged as a
  rotation risk. Sizes in `FATIGUE_T` in `backend/app/fatigue.py`.
- **AI news reader** (needs `ANTHROPIC_API_KEY`): on a match's News tab, *Read the latest news* has Claude search
  the web for confirmed team news, line-ups, manager news, rotation and motivation, and say where it backs up or
  argues against your rules. Cached for 3 hours per match, so it only costs when you tap it.

- **Line-up lock**: on matchday, once the official XIs are out (about an hour before kick-off, from ESPN), a regular
  left out counts as missing and anyone named counts as playing, so every pick re-scores.
- **Matchday context**: weather at the ground (Open-Meteo, free; strong wind 40+ km/h takes 3% off both sides'
  goals), the referee's card, foul and goal record since 2019 (from the football-data.co.uk files), derbies, dead
  rubbers and a manager under pressure (flags only), travel after an away European trip and early kick-offs.
- **Market moves** (needs `ODDS_API_KEY`): a price that moves 4+ points since first seen, or one bookmaker far out of
  line with the rest. The free host forgets first-seen prices when it restarts, so moves count from the last restart.
- **Confidence meter**: every bet card shows how many signals agree (model, price, recent hits, your rules, team news,
  market, weather) as green and red dots. It is a count, not a probability.
- **Results diary** (Home, *Diary →*): every suggested bet (your rule picks plus strong-meter picks) is logged with its
  factors, settled after the game, and the "Which factors win" table shows each factor's record. Kept on the phone.

What it changes:
- **The numbers**: a missing scorer or creator cuts his team's expected goals (a backup covers about half), a missing
  keeper or regular defenders add to the other side's. Older injuries count less, since recent results already show
  them. Capped at 20% down and 12% up, and only for games in the next round (that is what the injury feed covers).
  Bet cards say when news moved a chance ("NEWS −4") and show the stats-only number under *Why*. These sizes are
  estimates: there is no free record of past absences to backtest them. All sizes are in `NEWS_T` in
  `backend/app/news.py`.
- **Your rules**: never switched on or off by news. Each rule gets notes ("news backs it" / "news against"), and bet
  card chips show ⚠ NEWS when the news argues against a rule pick. Two of your items now fire automatically:
  *Missing main striker* and *New-manager lift* (from headlines, so check it is a real appointment).
- **The AI slip verdict** gets the team news too.

Set `NEWS=0` in `backend/.env` (or on Render) to switch it all off, or `NEWS_ADJUST=0` to keep the news and notes
but leave the model's numbers on stats alone.

## Run it

You need Python 3.11+ and Node 20+. On your phone install **Expo Go** (App Store / Play Store).

### 1. Server

```bash
cd backend
pip install -r requirements.txt
python -m app.pipeline              # downloads the data (about 10 seconds)
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Check http://localhost:8000/api/status in a browser.

Optional keys: copy `.env.example` to `.env` in `backend/` and fill in
- `ODDS_API_KEY` for real bookmaker prices (free at the-odds-api.com, 500 requests a month), and
- `ANTHROPIC_API_KEY` for the Claude verdicts and team synopses.

Without them you get clearly labelled demo odds and rule-based verdicts.

### 2. App

```bash
cd mobile
npm install
npx expo start
```

Scan the QR code with your phone camera (iPhone) or Expo Go (Android). The phone must be on the same Wi-Fi as the
computer; the app finds the server automatically on port 8000. If it can't, set the address yourself:
`EXPO_PUBLIC_API_URL=http://<your-computer-ip>:8000 npx expo start`. On Windows, allow Python through the firewall
when asked.

Press `w` in the Expo terminal to open it in a browser instead.

## Your rules

Andre's rulebook is built in (`backend/app/rules.py`; every threshold is in `THRESHOLDS` at the top so it is easy to
tune). Each rule is a test on this season's numbers only. When it fires, the match's Why tab shows it with the
bets it backs (tap to add) and any it says to leave off. Bet cards carry chips (BANKER, RULE, ★, SAFE UNDER, or
red LEAVE OFF / COIN FLIP). Home lists this week's rule picks, Games has a "★ My rules" filter, and the
auto-builder keeps coin flips and leave-off picks out (tick "Only legs my rules back" to build from rules alone).

Every rule shows your own record next to a backtest: the same test re-run on every Premier League game since
2019/20 using only the games before each match, compared with how often that bet lands in all games. The Why tab
also runs the checks on every game: similar opponents (this season, by table band), form weighed by who they
played, home and away records, rest days and cup/European fixtures (from ESPN when reachable).

Momentum and rest feed the model with sizes taken from that backtest. Both turned out small, so the nudges are small.

### This week's plan and My plan

Home has a "This week's plan" card that opens the plan in Andre's format (`GET /api/plan`): bankers, ★ games,
one safe pick (72%+) and one medium pick (55 to 72%) per game, and a wins-only slip (straight wins, 50%+). Coin
flips and leave-off picks never appear. "Edit my plan" holds his basics on the phone: stakes per tier, free bets,
when he analyses, his Number One teams (their games go first, marked ①) and the markets he has dropped (hidden in
Games, the plan and Build slip). The watch list also tracks damage-limitation away sides (Under 3.5) and better
sides away at patchy home sides (away or draw); both are backtested like every other rule. The Results diary has
a round review where each loss is tagged "style" or "bad luck".

## Live scores

- **ESPN's public feed** (no key) gives scores, events, stats and line-ups. It is unofficial, so it can change
  without notice. Set `ESPN_LIVE=0` in `backend/.env` to turn it off.
- **football-data.org** (free key, `FOOTBALL_DATA_KEY` in `backend/.env`) is the backup: scores only, so the
  live chances then update on score and time alone. Free plan: 10 requests a minute.
- The app only asks for updates while the Live screen is open: every 30 seconds during a game, otherwise not
  until the next kick-off. The server caches everything in between.
- The same feeds fill in this season's finished results (at start-up, at most every 6 hours, and as games end), so
  the model stays current even though openfootball lags.
- In-play chances: the pre-match goal rates are scaled to the time left (more goals come late in games), then
  adjusted for red cards (a quarter down for the side short-handed, a quarter up for the other), the score (the
  side behind pushes a little) and shots on target vs what the model expected by now. These are the model's
  numbers, not bookmaker in-play prices.

## Windows notes

- Use `npm.cmd` instead of `npm` (and `npx.cmd`) in PowerShell if you get a "scripts are disabled" error.
- Run the server and the app in **two separate windows**; leave both open.
- If `pip install` fails on the `anthropic` package with a long path error, enable long paths:
  run PowerShell as admin and `New-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem" -Name LongPathsEnabled -Value 1 -PropertyType DWORD -Force`, then restart.
- Put your keys in `backend\.env` (one per line, e.g. `ODDS_API_KEY=...`), then restart the server.
  The home screen badge turns to **Live odds** when it works.

## Odds API usage (free plan: 500 credits a month)

- The fixture list with match result and totals prices costs about **2 credits** and is cached for 15 minutes.
- Opening a match (or a slip/feed filtered to that match) fetches BTTS, double chance and alternate/team totals:
  about **4 credits** per match, cached for 30 minutes.
- The home screen shows how many credits are left.

## How the numbers are made

1. **Goals model:** time-weighted Poisson (half-life ~6 months) rating every team's attack and defence from all
   Premier League matches since 2019/20, with a home advantage term and a weak prior for promoted sides.
2. **Play styles:** each team-season is tagged from shots for/against, conversion, fouls+cards and corners
   (z-scores vs the league): Dominant attacking, High press, Counter-attacking, Low block, Open end-to-end, Balanced.
   Table tiers: top 6 / mid table / bottom 6.
3. **Patterns:** how sides of this style did against this tier, beyond what their season form predicted, nudges
   expected goals (±12% max, shrunk by sample size).
4. **Season phase:** early, winter congestion, spring, run-in splits nudge expected goals (±10% max).
5. **Value:** model probability vs 1/odds; 3+ points is flagged as value. Same-game legs use the exact joint
   probability from the scoreline grid.
6. **Why text:** every selection gets a short reason built from the same numbers (expected goals, recent hit
   counts, style matchup).
7. **AI bet analyst:** Claude (`claude-opus-5-5`) gets the slip plus all of the above and returns back/lean/avoid with
   confidence and reasoning. It is told to use only the numbers provided.

## Data sources and limits

| Data | Source | Note |
| --- | --- | --- |
| 2019/20 to 2025/26 results and match stats | football-data.co.uk via github.com/datasets/football-datasets | free |
| 2026/27 fixtures and scores | github.com/openfootball/football.json | free, but updates lag: check "Results to" on the home screen |
| Odds | The Odds API (UK bookmakers) | needs free key; demo prices otherwise |
| Live scores, events, stats | ESPN public feed | free, no key, unofficial |
| Live scores backup | football-data.org | free key |
| Injuries, suspensions, player importance | Fantasy Premier League feed | free, no key, unofficial |
| Team headlines | BBC Sport team feeds, Google News | free, no key |
| AI news reader | Claude with web search | needs ANTHROPIC_API_KEY; only runs when you tap it |

No possession or xG data is free, so styles use shot, foul and corner proxies.

Refresh data any time with `python -m app.pipeline` (or `POST /api/refresh`).

This is an analysis tool, not financial advice. Please gamble responsibly (BeGambleAware.org).

## Online version (use it from your phone, PC off)

The server also serves a web version of the app, so one online service gives you the whole thing in your phone's
browser. `Dockerfile` builds it and `render.yaml` sets it up on Render's free plan.

- Every push to the GitHub repo redeploys automatically (takes a few minutes).
- Set `APP_PASSWORD` in Render so only you can open it (the browser asks once; any username works).
- Keys (`ODDS_API_KEY`, `ANTHROPIC_API_KEY`, `FOOTBALL_DATA_KEY`) go in Render's Environment page, not in the repo.
- The free plan sleeps after 15 minutes idle, so the first open after a break takes about a minute.
- On iPhone, open it in Safari, tap Share, then *Add to Home Screen* to get an icon like an app.
- Saved slips live in the phone browser's storage, so they stay on that phone.
