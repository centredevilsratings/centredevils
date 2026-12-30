import { useEffect, useRef, useState } from 'react'
import { BANK, PERFECT_NAME, correctCount, dayNumber, isCorrect, kitty, packName, sponsorFor, type Pick, type Round } from './game'
import { track } from './analytics'
import { cardBlob, copy } from './share'
import type { Mode } from './Play'
import { Countdown, SponsorLine, Wordmark, money } from './ui'

type Props = {
  mode: Mode; packId: string; day: string; rounds: Round[]; picks: Pick[]
  onHome: () => void; onStreak: () => void; onYesterday: () => void
}

export function Results({ mode, packId, day, rounds, picks, onHome, onStreak, onYesterday }: Props) {
  const daily = mode === 'daily'
  const sponsor = sponsorFor(packId)
  const total = kitty(rounds, picks), right = correctCount(rounds, picks)
  const perfect = daily && right === rounds.length
  const pack = packId === 'all' ? '' : ` · ${packName(packId)}`
  const title = `Higher or Lower: Transfer Fees${daily ? ` #${dayNumber(day)}` : ' · Streak'}${pack}`
  const strip = daily ? '\n' + picks.map((p, i) => (isCorrect(rounds[i], p) ? '🟩' : '🟥')).join('') : ''
  const text = `${title}\nKitty: ${money(total)}${perfect ? ` · ${PERFECT_NAME}` : daily ? '' : ` · ${right} in a row`}${strip}`
  const link = `${location.origin}${location.pathname}?utm_source=share&utm_medium=social${packId === 'all' ? '' : `&pack=${packId}`}`

  const blob = useRef<Blob>(null)
  const [img, setImg] = useState<string>()
  const [msg, setMsg] = useState('')

  // Drawn up front: iOS only allows a share sheet straight from the tap, with no waiting in between.
  useEffect(() => {
    let url = ''
    const date = new Date(day).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })
    cardBlob({
      label: daily ? `DAILY #${dayNumber(day)} · ${date.toUpperCase()}` : 'STREAK MODE',
      kitty: money(total),
      bars: picks.map((p, i) => ({ h: BANK[rounds[i].band] / BANK[3], ok: isCorrect(rounds[i], p) })).slice(-30),
      caption: daily ? `${right} OF ${rounds.length} CALLED` : `${right} IN A ROW`,
      pack: (packId === 'all' ? 'Higher or Lower' : packName(packId)).toUpperCase(),
      badge: perfect ? PERFECT_NAME : undefined,
      sponsor: sponsor ? `${sponsor.line ?? 'Presented by'} ${sponsor.name}` : undefined,
    }).then((b) => {
      blob.current = b
      setImg((url = URL.createObjectURL(b)))
    }, () => setMsg('Could not draw the share card. You can still copy your result.'))
    return () => URL.revokeObjectURL(url)
  }, [])

  const copyResult = async (hint: string) =>
    setMsg((await copy(`${text}\n${link}`)) ? `Result copied. ${hint}` : 'Press and hold the card to save it, then post it on X.')

  const share = async () => {
    const file = blob.current && new File([blob.current], 'transfer-kitty.png', { type: 'image/png' })
    const native = !!file && !!navigator.canShare?.({ files: [file] })
    track('share_click', { method: native ? 'native' : 'copy', mode, pack: packId })
    if (native) {
      try {
        return await navigator.share({ files: [file], text: `${text}\n${link}` })
      } catch (e) {
        if ((e as Error).name === 'AbortError') return // the player closed the share sheet
      }
    }
    copyResult('Press and hold the card to save the image.')
  }

  return (
    <>
      <header className="top">
        <Wordmark onClick={onHome} />
        {daily && <Countdown />}
      </header>
      {img ? <img className="card" src={img} alt={text.replace(/\n.*$/, '')} /> : <div className="card" />}
      <p className="msg" aria-live="polite">{msg}</p>
      <SponsorLine sponsor={sponsor} />
      <div className="btns">
        <button className="btn hi wide" onClick={share}>Share my kitty</button>
      </div>
      <nav className="links">
        <button onClick={() => { track('share_click', { method: 'copy_link', mode, pack: packId }); copyResult('') }}>Copy result</button>
        <a
          href={`https://x.com/intent/post?text=${encodeURIComponent(text)}&url=${encodeURIComponent(link)}`}
          target="_blank"
          rel="noopener"
          onClick={() => track('share_click', { method: 'x_intent', mode, pack: packId })}
        >
          Post on X
        </a>
        <button onClick={onYesterday}>Yesterday's fees</button>
      </nav>
      <div className="btns">
        <button className="btn ghost wide" onClick={onStreak}>{daily ? 'Play streak mode' : 'Go again'}</button>
      </div>
    </>
  )
}
