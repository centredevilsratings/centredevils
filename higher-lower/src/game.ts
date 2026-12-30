import rows from '../data/transfers.json'
import sponsorCfg from '../config/sponsor.json'

export type Transfer = {
  id: string
  player: string
  from: string
  to: string
  feeM: number
  currency: string
  year: number
  window: 'summer' | 'winter'
  clubs: string[]
  sourceUrl: string
  verifiedOn: string
}
export type Band = 0 | 1 | 2 | 3 // wide, medium, narrow, razor
export type Round = { a: Transfer; b: Transfer; band: Band }
export type Pick = 'h' | 'l' | 't' // higher, lower, timed out
export type Sponsor = { name: string; url?: string; line?: string }

export const transfers = rows as Transfer[]
export const SYMBOL = ({ GBP: '£', EUR: '€', USD: '$' } as Record<string, string>)[transfers[0]?.currency] ?? ''

export const ROUND_SECONDS = 10
export const RESET_HOUR_UK = 0 // the daily set rolls over at this hour, UK time
export const LAUNCH_DAY = '2026-12-30' // daily set #1, shown on share posts
export const BANK = [20, 40, 60, 80] // kitty banked per band, in millions
export const DAILY_BANDS: Band[] = [0, 0, 1, 1, 1, 2, 2, 2, 3, 3] // banks 500 when all ten are right
export const PERFECT_NAME = 'Perfect Window'

// ---- daily seed ----

const london = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/London', year: 'numeric', month: '2-digit', day: '2-digit' })
const londonClock = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/London', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })

/** The game day (YYYY-MM-DD) in UK time. Everyone on the same day gets the same set. */
export const ukDay = (now = new Date()) => london.format(new Date(now.getTime() - RESET_HOUR_UK * 3600e3))
export const addDays = (day: string, n: number) => new Date(Date.parse(day) + n * 864e5).toISOString().slice(0, 10)
export const daysBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / 864e5)
export const dayNumber = (day: string) => daysBetween(LAUNCH_DAY, day) + 1

/** Milliseconds until the next daily set. */
export function msToReset(now = new Date()) {
  const [h, m, s] = londonClock.format(now).split(':').map(Number)
  return ((24 + RESET_HOUR_UK) * 3600 - (h * 3600 + m * 60 + s)) % 86400 * 1000 || 86400e3
}

/** Seeded random numbers in [0, 1): FNV-1a hash of the seed feeding mulberry32. */
export function rng(seed: string) {
  let h = 2166136261
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619)
  return () => {
    h = (h + 0x6d2b79f5) | 0
    let t = Math.imul(h ^ (h >>> 15), 1 | h)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

// ---- pairing ----

/** How tight the gap is: the smaller fee as a share of the larger. */
export function bandOf(x: number, y: number): Band {
  const r = Math.min(x, y) / Math.max(x, y)
  return r < 0.5 ? 0 : r < 0.75 ? 1 : r < 0.9 ? 2 : 3
}

/**
 * One fresh pair in the wanted band, or the nearest band that still has one.
 * Never pairs equal fees. `used` holds player names, so nobody appears twice in a set.
 */
export function pickPair(pool: Transfer[], used: Set<string>, want: Band, rand: () => number): Round | null {
  const free = pool.filter((t) => !used.has(t.player))
  const byBand: [Transfer, Transfer][][] = [[], [], [], []]
  for (let i = 0; i < free.length; i++)
    for (let j = i + 1; j < free.length; j++) {
      const a = free[i], b = free[j]
      if (a.feeM !== b.feeM && a.player !== b.player) byBand[bandOf(a.feeM, b.feeM)].push([a, b])
    }
  const band = ([0, 1, 2, 3] as Band[]).sort((p, q) => Math.abs(p - want) - Math.abs(q - want)).find((b) => byBand[b].length)
  if (band === undefined) return null
  const [a, b] = byBand[band][Math.floor(rand() * byBand[band].length)]
  used.add(a.player).add(b.player)
  return rand() < 0.5 ? { a, b, band } : { a: b, b: a, band }
}

/** The ten rounds for a day and pack: wide gaps first, razor-thin last. */
export function dailySet(pool: Transfer[], day: string, packId: string): Round[] {
  const rand = rng(`${day}:${packId}`), used = new Set<string>(), out: Round[] = []
  // tightest bands draw first: they have the fewest candidate pairs
  for (let i = DAILY_BANDS.length - 1; i >= 0; i--) {
    const r = pickPair(pool, used, DAILY_BANDS[i], rand)
    if (r) out[i] = r
  }
  return out.filter(Boolean)
}

/** Streak mode ramps one band every three survived rounds. */
export const streakBand = (survived: number) => Math.min(3, Math.floor(survived / 3)) as Band

// ---- scoring ----

export const isHigher = (r: Round) => r.b.feeM > r.a.feeM
export const isCorrect = (r: Round, p: Pick) => p !== 't' && (p === 'h') === isHigher(r)
export const banked = (r: Round, p: Pick) => (isCorrect(r, p) ? BANK[r.band] : 0)
export const kitty = (rounds: Round[], picks: Pick[]) => picks.reduce((sum, p, i) => sum + banked(rounds[i], p), 0)
export const correctCount = (rounds: Round[], picks: Pick[]) => picks.filter((p, i) => isCorrect(rounds[i], p)).length

// ---- packs and sponsors ----

export const PACKS: { id: string; name: string; has: (t: Transfer) => boolean }[] = [
  { id: 'all', name: 'All deals', has: () => true },
  { id: 'january', name: 'January Window', has: (t) => t.window === 'winter' },
  { id: 'man-utd', name: 'Man Utd', has: (t) => t.clubs.includes('Manchester United') },
  { id: 'liverpool', name: 'Liverpool', has: (t) => t.clubs.includes('Liverpool') },
  { id: 'man-city', name: 'Man City', has: (t) => t.clubs.includes('Manchester City') },
]
export const packName = (id: string) => PACKS.find((p) => p.id === id)!.name
export const poolFor = (id: string) => transfers.filter(PACKS.find((p) => p.id === id)!.has)

const sponsors = sponsorCfg as { site: Sponsor | null; packs: Record<string, Sponsor>; sponsoredRound: number }
/** A pack's own sponsor wins over the site-wide one. Null means every slot stays empty. */
export const sponsorFor = (packId: string): Sponsor | null => sponsors.packs[packId] ?? sponsors.site ?? null
export const SPONSORED_ROUND = sponsors.sponsoredRound
