import { useEffect, useRef, useState, type ReactNode } from 'react'
import { SYMBOL, msToReset, type Sponsor, type Transfer } from './game'
import { clubColour } from './clubs'

export const money = (m: number) => `${SYMBOL}${+m.toFixed(2)}m`

export function Wordmark({ onClick }: { onClick?: () => void }) {
  return (
    <button className="wm" onClick={onClick} aria-label="CentreGoals: back to the start">
      CENTRE<b>GOALS</b>
    </button>
  )
}

/** Renders nothing without a sponsor, so an empty config leaves no gap. */
export function SponsorLine({ sponsor, prefix }: { sponsor: Sponsor | null; prefix?: string }) {
  if (!sponsor) return null
  const label = `${prefix ?? sponsor.line ?? 'Presented by'} ${sponsor.name}`
  return (
    <p className="spon">
      {sponsor.url ? <a href={sponsor.url} target="_blank" rel="sponsored noopener">{label}</a> : label}
    </p>
  )
}

export function Countdown() {
  const [ms, setMs] = useState(() => msToReset())
  useEffect(() => {
    const id = setInterval(() => setMs(msToReset()), 1000)
    return () => clearInterval(id)
  }, [])
  const s = Math.floor(ms / 1000)
  const p = (n: number) => String(n).padStart(2, '0')
  return <span className="tag">New deals in {p(Math.floor(s / 3600))}:{p(Math.floor(s / 60) % 60)}:{p(s % 60)}</span>
}

/** Counts a fee up from zero, then calls onDone. Skips the animation for reduced motion. */
export function CountUp({ to, onDone }: { to: number; onDone: () => void }) {
  const [v, setV] = useState(0)
  const done = useRef(onDone)
  done.current = onDone
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setV(to)
      done.current()
      return
    }
    let raf = 0
    const t0 = performance.now()
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / 900)
      setV(to * (1 - (1 - p) ** 3))
      if (p < 1) raf = requestAnimationFrame(tick)
      else done.current()
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [to])
  return <>{v === to ? money(to) : `${SYMBOL}${v.toFixed(1)}m`}</>
}

export function Panel({ t, fee }: { t: Transfer; fee: ReactNode }) {
  const band = `linear-gradient(112deg, ${clubColour(t.from)} 0 51%, var(--panel) 51% 52.5%, ${clubColour(t.to)} 52.5% 100%)`
  return (
    <article className="panel">
      <div className="band" style={{ background: band }} />
      <div className="in">
        <h2 className="nm">{t.player}</h2>
        <p className="rt">
          {t.from} → {t.to} · {t.window === 'winter' ? 'January' : 'Summer'} {t.year}
        </p>
        {fee}
      </div>
    </article>
  )
}
