export type Card = {
  label: string // top right, e.g. "DAILY #12 · 30 DEC"
  kitty: string
  bars: { h: number; ok: boolean }[] // h is 0..1
  caption: string
  pack: string
  badge?: string
  sponsor?: string
}

const token = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()

/** Draws the 1080x1350 share card as a PNG. Colours and fonts come from the CSS brand tokens. */
export async function cardBlob(card: Card): Promise<Blob> {
  const W = 1080, H = 1350, P = 96
  const canvas = Object.assign(document.createElement('canvas'), { width: W, height: H })
  const c = canvas.getContext('2d')!
  const display = token('--font-display'), body = token('--font-body')
  await document.fonts.load(`900 100px ${display}`).catch(() => {}) // draw with the brand font, or fall back if it cannot load

  const text = (s: string, x: number, y: number, font: string, colour: string, align: CanvasTextAlign = 'left', spacing = 0) => {
    c.font = font
    c.fillStyle = token(colour)
    c.textAlign = align
    c.letterSpacing = `${spacing}px`
    c.fillText(s, x, y)
    return c.measureText(s).width
  }
  const box = (x: number, y: number, w: number, h: number, r: number) => {
    c.beginPath()
    if (c.roundRect) c.roundRect(x, y, w, h, r)
    else c.rect(x, y, w, h)
  }
  c.lineWidth = 3
  c.strokeStyle = token('--line')

  c.fillStyle = token('--bg')
  c.fillRect(0, 0, W, H)
  box(36, 36, W - 72, H - 72, 60)
  c.fillStyle = token('--panel')
  c.fill()
  c.stroke()

  const wm = text('CENTRE', P, 168, `900 44px ${display}`, '--text')
  text('GOALS', P + wm, 168, `900 44px ${display}`, '--accent')
  text(card.label, W - P, 164, `600 28px ${body}`, '--mute', 'right', 4)

  text('TRANSFER KITTY', P, 318, `600 30px ${body}`, '--mute', 'left', 6)
  let size = 240
  do {
    size -= 10
    c.font = `900 ${size}px ${display}`
    c.letterSpacing = `${-size * 0.04}px`
  } while (c.measureText(card.kitty).width > W - 2 * P && size > 60)
  text(card.kitty, P - size * 0.04, 530, `900 ${size}px ${display}`, '--accent', 'left', -size * 0.04)

  if (card.badge) {
    c.font = `900 30px ${display}`
    c.letterSpacing = '0px'
    box(P, 580, c.measureText(card.badge.toUpperCase()).width + 60, 72, 36)
    c.fillStyle = token('--accent')
    c.fill()
    text(card.badge.toUpperCase(), P + 30, 627, `900 30px ${display}`, '--on-accent')
  }

  const top = card.badge ? 710 : 630, base = card.sponsor ? 1010 : 1100, gap = 14
  const bw = (W - 2 * P - gap * (card.bars.length - 1)) / card.bars.length
  card.bars.forEach((bar, i) => {
    const h = bar.ok ? Math.max(24, bar.h * (base - top)) : 16
    box(P + i * (bw + gap), base - h, bw, h, Math.min(12, bw / 2))
    c.fillStyle = token(bar.ok ? '--accent' : '--danger')
    c.fill()
  })
  text(card.caption, P, base + 58, `600 28px ${body}`, '--mute', 'left', 3)
  text(card.pack, W - P, base + 58, `600 28px ${body}`, '--mute', 'right', 3)

  if (card.sponsor) {
    box(P, 1120, W - 2 * P, 92, 24)
    c.stroke()
    text(card.sponsor.toUpperCase(), W / 2, 1177, `600 28px ${body}`, '--mute', 'center', 4)
  }
  text('HIGHER OR LOWER: TRANSFER FEES', P, 1272, `900 22px ${display}`, '--text')
  text(location.host, W - P, 1272, `600 26px ${body}`, '--mute', 'right')

  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('Could not draw the card'))), 'image/png'))
}

/** Copies text, with a fallback for browsers that block the clipboard API (some in-app browsers). */
export async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    const ta = Object.assign(document.createElement('textarea'), { value: text })
    ta.style.cssText = 'position:fixed;opacity:0'
    document.body.append(ta)
    ta.select()
    const ok = document.execCommand('copy')
    ta.remove()
    return ok
  }
}
