import { useEffect, useState } from 'react'
import {
  DAILY_BANDS, PACKS, addDays, correctCount, dailySet, isCorrect, isHigher, kitty, packName, poolFor, sponsorFor, ukDay,
  type Pick, type Round,
} from './game'
import { initAnalytics, track } from './analytics'
import { load } from './store'
import { Play, type Mode } from './Play'
import { Results } from './Results'
import { Countdown, SponsorLine, Wordmark, money } from './ui'

type View =
  | { v: 'home' }
  | { v: 'yesterday' }
  | { v: 'play'; mode: Mode; day: string; run: number } // run remounts the game for "go again"
  | { v: 'done'; mode: Mode; day: string; rounds: Round[]; picks: Pick[] }

const packFromUrl = () => {
  const p = new URLSearchParams(location.search).get('pack')
  return PACKS.some((x) => x.id === p) ? p! : 'all'
}

export default function App() {
  const [day, setDay] = useState(() => ukDay())
  const [packId, setPackId] = useState(packFromUrl)
  const [view, setView] = useState<View>({ v: 'home' })
  const home = () => setView({ v: 'home' })
  const play = (mode: Mode) => setView({ v: 'play', mode, day, run: Date.now() })

  useEffect(() => {
    initAnalytics(ukDay())
    if (packId !== 'all') track('pack_open', { pack: packId })
    const id = setInterval(() => setDay(ukDay()), 1000) // a new set appears the moment the day rolls over
    return () => clearInterval(id)
  }, [])

  if (view.v === 'play')
    return (
      <Play
        key={view.run}
        mode={view.mode}
        packId={packId}
        day={view.day}
        onHome={home}
        onDone={(rounds, picks) => setView({ v: 'done', mode: view.mode, day: view.day, rounds, picks })}
      />
    )
  if (view.v === 'done')
    return <Results {...view} packId={packId} onHome={home} onStreak={() => play('streak')} onYesterday={() => setView({ v: 'yesterday' })} />
  if (view.v === 'yesterday') return <Yesterday packId={packId} day={addDays(day, -1)} onHome={home} />

  const sponsor = sponsorFor(packId)
  const rounds = dailySet(poolFor(packId), day, packId)
  const picks = load<Pick[]>(`d:${packId}:${day}`) ?? []
  const done = picks.length >= rounds.length
  const best = load<number>(`best:${packId}`)
  return (
    <>
      <header className="top">
        <Wordmark />
        <span className="tag">Free daily game</span>
      </header>
      <SponsorLine sponsor={sponsor} />
      <h1 className="h1">
        Higher
        <br />
        or Lower
        <small>Transfer fees</small>
      </h1>
      <p className="lede">
        It's deadline day and you're the sporting director. Ten deals, ten seconds each. Bank a transfer kitty worth bragging about.
      </p>
      <div className="chips" role="group" aria-label="Choose a pack">
        {PACKS.map((p) => (
          <button
            key={p.id}
            aria-pressed={p.id === packId}
            onClick={() => {
              setPackId(p.id)
              track('pack_open', { pack: p.id })
            }}
          >
            {p.name}
          </button>
        ))}
      </div>
      <div className="btns">
        {done ? (
          <button className="btn wide" onClick={() => setView({ v: 'done', mode: 'daily', day, rounds, picks })}>
            Today: {money(kitty(rounds, picks))} · {correctCount(rounds, picks)}/{DAILY_BANDS.length}
          </button>
        ) : (
          <button className="btn hi wide" onClick={() => play('daily')}>
            {picks.length ? `Resume at deal ${picks.length + 1}` : "Play today's 10"}
          </button>
        )}
        <button className="btn ghost wide" onClick={() => play('streak')}>
          Streak mode{best ? ` · best ${money(best)}` : ''}
        </button>
      </div>
      <nav className="links">
        <button onClick={() => setView({ v: 'yesterday' })}>Yesterday's fees</button>
        <Countdown />
      </nav>
      <footer className="foot">
        Fees as reported at the time of each deal. Data: Wikipedia, CC BY-SA 4.0. Free to play: no stakes, no entry fee, no prizes.
      </footer>
    </>
  )
}

function Yesterday({ packId, day, onHome }: { packId: string; day: string; onHome: () => void }) {
  const rounds = dailySet(poolFor(packId), day, packId)
  const picks = load<Pick[]>(`d:${packId}:${day}`) ?? []
  return (
    <>
      <header className="top">
        <Wordmark onClick={onHome} />
        <span className="tag">{packName(packId)}</span>
      </header>
      <h1 className="h2">Yesterday's fees</h1>
      <ol className="ylist">
        {rounds.map((r, i) => (
          <li key={i}>
            {[r.a, r.b].map((t) => (
              <div key={t.id}>
                {t.player}, {t.from} → {t.to}
                <span>{money(t.feeM)}</span>
              </div>
            ))}
            <em className={picks[i] ? (isCorrect(r, picks[i]) ? 'ok' : 'no') : ''}>
              {isHigher(r) ? 'Higher' : 'Lower'}
              {picks[i] ? (isCorrect(r, picks[i]) ? ' · you called it' : ' · you missed it') : ''}
            </em>
          </li>
        ))}
      </ol>
      <div className="btns">
        <button className="btn wide" onClick={onHome}>Back</button>
      </div>
    </>
  )
}
