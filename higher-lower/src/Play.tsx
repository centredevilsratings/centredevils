import { useEffect, useMemo, useRef, useState } from 'react'
import {
  BANK, ROUND_SECONDS, SPONSORED_ROUND, SYMBOL, correctCount, dailySet, isCorrect, isHigher, kitty, pickPair, poolFor,
  sponsorFor, streakBand, type Pick, type Round,
} from './game'
import { track } from './analytics'
import { load, save } from './store'
import { CountUp, Panel, SponsorLine, Wordmark, money } from './ui'

export type Mode = 'daily' | 'streak'
type Props = { mode: Mode; packId: string; day: string; onDone: (rounds: Round[], picks: Pick[]) => void; onHome: () => void }

export function Play({ mode, packId, day, onDone, onHome }: Props) {
  const daily = mode === 'daily'
  const pool = useMemo(() => poolFor(packId), [packId])
  const used = useRef(new Set<string>()).current
  // streak mode deals forever: once every player has appeared, start the pool again
  const deal = (survived: number) =>
    pickPair(pool, used, streakBand(survived), Math.random) ?? (used.clear(), pickPair(pool, used, streakBand(survived), Math.random)!)
  const saveKey = `d:${packId}:${day}`

  const [rounds, setRounds] = useState<Round[]>(() => (daily ? dailySet(pool, day, packId) : [deal(0)]))
  const [picks, setPicks] = useState<Pick[]>(() => (daily ? (load<Pick[]>(saveKey) ?? []) : []))
  const [revealed, setRevealed] = useState(false)
  const [counted, setCounted] = useState(false) // the fee count-up has finished
  const [left, setLeft] = useState(ROUND_SECONDS)
  const nextBtn = useRef<HTMLButtonElement>(null)

  const idx = revealed ? picks.length - 1 : picks.length
  const round = rounds[idx]
  const ok = revealed && isCorrect(round, picks[idx])
  const over = revealed && (daily ? picks.length === rounds.length : !ok)
  const settled = counted ? picks : picks.slice(0, idx) // keep the result off screen until the count-up lands
  const sponsor = sponsorFor(packId)

  const answer = (p: Pick) => {
    if (revealed) return
    const next = [...picks, p]
    setPicks(next)
    setCounted(false)
    setRevealed(true)
    if (daily) save(saveKey, next) // one attempt a day: a reload resumes here
    track('round_answer', { mode, pack: packId, round: next.length, band: round.band, correct: isCorrect(round, p), timed_out: p === 't' })
  }
  const answerRef = useRef(answer)
  answerRef.current = answer

  const next = () => {
    if (over) {
      const total = kitty(rounds, picks)
      if (!daily && total > (load<number>(`best:${packId}`) ?? 0)) save(`best:${packId}`, total)
      track('game_complete', { mode, pack: packId, kitty: total, correct: correctCount(rounds, picks), rounds: picks.length })
      return onDone(rounds, picks)
    }
    if (!daily) setRounds([...rounds, deal(picks.length)])
    setRevealed(false)
  }

  useEffect(() => {
    if (!picks.length) track('game_start', { mode, pack: packId })
  }, [])

  useEffect(() => {
    if (revealed) return
    const end = performance.now() + ROUND_SECONDS * 1000
    setLeft(ROUND_SECONDS)
    const id = setInterval(() => {
      const s = (end - performance.now()) / 1000
      if (s > 0) return setLeft(Math.ceil(s))
      clearInterval(id)
      answerRef.current('t')
    }, 100)
    return () => clearInterval(id)
  }, [idx, revealed])

  useEffect(() => {
    if (counted) nextBtn.current?.focus()
  }, [counted])

  const gap = money(Math.abs(round.a.feeM - round.b.feeM))
  return (
    <>
      <header className="top">
        <Wordmark onClick={onHome} />
        <div className="kitty">
          <span>Kitty</span>
          {money(kitty(rounds, settled))}
        </div>
      </header>
      {daily ? (
        <div className="segs" role="img" aria-label={`Deal ${idx + 1} of ${rounds.length}`}>
          {rounds.map((r, i) => (
            <i key={i} className={i < settled.length ? (isCorrect(r, picks[i]) ? 'ok' : 'no') : i === idx ? 'now' : ''} />
          ))}
        </div>
      ) : (
        <p className="tag row">Streak mode · deal {idx + 1}</p>
      )}
      {daily && idx + 1 === SPONSORED_ROUND && <SponsorLine sponsor={sponsor} prefix="This deal presented by" />}

      <Panel t={round.a} fee={<p className="fee">{money(round.a.feeM)}</p>} />
      <div className={revealed ? 'fuse off' : 'fuse'}>
        <i key={idx} style={{ ['--secs' as string]: `${ROUND_SECONDS}s` }} />
        <span aria-hidden>{revealed ? (counted ? (ok ? '✓' : '✕') : '') : `0:${String(left).padStart(2, '0')}`}</span>
      </div>
      <Panel
        t={round.b}
        fee={
          revealed ? (
            <p className={`fee ${counted ? (ok ? 'good' : 'bad') : ''}`}>
              <CountUp key={idx} to={round.b.feeM} onDone={() => setCounted(true)} />
              {counted && ok && <span className="chip">+{money(BANK[round.band])}</span>}
            </p>
          ) : (
            <p className="fee hidden">
              <span aria-hidden>{SYMBOL}??.?m</span>
              <span className="sr">Fee hidden</span>
            </p>
          )
        }
      />

      <p className="note" aria-live="polite">
        {!revealed && (
          <>
            Did <b>{round.b.player}</b> cost more or less than {money(round.a.feeM)}?
          </>
        )}
        {counted && (
          <>
            <b>{isHigher(round) ? 'Higher' : 'Lower'} was the call.</b>{' '}
            {ok
              ? `${round.band > 1 ? 'Only ' : ''}${gap} between them, so it banks ${money(BANK[round.band])}.`
              : picks[idx] === 't'
                ? 'The window shut on you. Nothing banked.'
                : 'Nothing banked.'}
          </>
        )}
      </p>

      <div className="btns">
        {revealed ? (
          <button ref={nextBtn} className="btn wide" disabled={!counted} onClick={next}>
            {over ? (daily ? 'See my kitty' : 'See my run') : 'Next deal →'}
          </button>
        ) : (
          <>
            <button className="btn hi" onClick={() => answer('h')}>▲ Higher</button>
            <button className="btn" onClick={() => answer('l')}>▼ Lower</button>
          </>
        )}
      </div>
    </>
  )
}
