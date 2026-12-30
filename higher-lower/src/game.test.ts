import { describe, expect, it } from 'vitest'
import {
  BANK, DAILY_BANDS, PACKS, addDays, bandOf, banked, dailySet, dayNumber, isCorrect, isHigher, kitty, msToReset,
  pickPair, poolFor, rng, streakBand, transfers, ukDay, type Pick, type Round, type Transfer,
} from './game'

const row = (i: number, feeM: number): Transfer => ({
  id: `t${i}`, player: `Player ${i}`, from: 'A', to: 'B', feeM, currency: 'GBP', year: 2024,
  window: i % 3 ? 'summer' : 'winter', clubs: ['A', 'B'], sourceUrl: '', verifiedOn: '',
})
// 60 rows from 6m to 124m, with a few repeated fees to exercise the never-equal rule
const pool = Array.from({ length: 60 }, (_, i) => row(i, i % 10 === 9 ? 50 : 6 + i * 2))
const right = (r: Round): Pick => (isHigher(r) ? 'h' : 'l')
const wrong = (r: Round): Pick => (isHigher(r) ? 'l' : 'h')

describe('daily seed', () => {
  it('rolls the day over at midnight UK time, in winter and in summer', () => {
    expect(ukDay(new Date('2026-12-31T23:59:59Z'))).toBe('2026-12-31')
    expect(ukDay(new Date('2027-01-01T00:00:00Z'))).toBe('2027-01-01')
    expect(ukDay(new Date('2026-06-30T22:59:59Z'))).toBe('2026-06-30') // 23:59 BST
    expect(ukDay(new Date('2026-06-30T23:00:00Z'))).toBe('2026-07-01') // 00:00 BST
  })
  it('counts down to the next set', () => {
    expect(msToReset(new Date('2026-12-31T23:59:50Z'))).toBe(10_000)
    expect(msToReset(new Date('2026-06-30T22:00:00Z'))).toBe(3600_000)
    expect(msToReset(new Date('2027-01-01T00:00:00Z'))).toBe(86400_000)
  })
  it('numbers days from launch', () => {
    expect(dayNumber('2026-12-30')).toBe(1)
    expect(dayNumber(addDays('2026-12-30', 40))).toBe(41)
  })
  it('gives everyone the same set for a day and pack', () => {
    expect(dailySet(pool, '2027-01-05', 'all')).toEqual(dailySet(pool, '2027-01-05', 'all'))
    expect(rng('x')()).toBe(rng('x')())
  })
  it('changes the set with the day and with the pack', () => {
    const ids = (s: Round[]) => s.map((r) => r.a.id + r.b.id).join()
    expect(ids(dailySet(pool, '2027-01-05', 'all'))).not.toBe(ids(dailySet(pool, '2027-01-06', 'all')))
    expect(ids(dailySet(pool, '2027-01-05', 'all'))).not.toBe(ids(dailySet(pool, '2027-01-05', 'january')))
  })
})

describe('pairing', () => {
  it('bands a pair by how close the fees are', () => {
    expect([bandOf(100, 49), bandOf(100, 50), bandOf(100, 74), bandOf(100, 75), bandOf(100, 89), bandOf(100, 90)]).toEqual([0, 1, 1, 2, 2, 3])
    expect(bandOf(49, 100)).toBe(0)
  })
  it('deals ten rounds that ramp from wide to razor', () => {
    for (let d = 0; d < 50; d++) {
      const set = dailySet(pool, addDays('2027-01-01', d), 'all')
      expect(set.map((r) => r.band)).toEqual(DAILY_BANDS)
      for (const r of set) expect(bandOf(r.a.feeM, r.b.feeM)).toBe(r.band)
    }
  })
  it('never pairs equal fees and never repeats a player in a set', () => {
    for (let d = 0; d < 50; d++) {
      const set = dailySet(pool, addDays('2027-01-01', d), 'all')
      const players = set.flatMap((r) => [r.a.player, r.b.player])
      expect(new Set(players).size).toBe(20)
      for (const r of set) expect(r.a.feeM).not.toBe(r.b.feeM)
    }
  })
  it('puts the dearer deal on either side', () => {
    const sides = new Set(Array.from({ length: 30 }, (_, d) => dailySet(pool, addDays('2027-01-01', d), 'all')).flat().map(isHigher))
    expect(sides.size).toBe(2)
  })
  it('falls back to the nearest band, and gives up rather than pair equal fees', () => {
    const farApart = [row(1, 10), row(2, 100)]
    expect(pickPair(farApart, new Set(), 3, Math.random)?.band).toBe(0)
    expect(pickPair([row(1, 50), row(2, 50)], new Set(), 0, Math.random)).toBeNull()
    expect(pickPair(farApart, new Set(['Player 1']), 0, Math.random)).toBeNull()
  })
  it('ramps streak mode every three rounds', () => {
    expect([0, 2, 3, 6, 9, 50].map(streakBand)).toEqual([0, 0, 1, 2, 3, 3])
  })
})

describe('scoring', () => {
  const set = dailySet(pool, '2027-01-05', 'all')
  it('banks more for tighter gaps and exactly 500 for a perfect day', () => {
    expect(BANK).toEqual([20, 40, 60, 80])
    expect(kitty(set, set.map(right))).toBe(500)
  })
  it('banks nothing for a wrong call or a timeout', () => {
    expect(kitty(set, set.map(wrong))).toBe(0)
    expect(banked(set[9], 't')).toBe(0)
    expect(isCorrect(set[0], 't')).toBe(false)
  })
  it('adds up a mixed day', () => {
    const picks = set.map((r, i) => (i === 5 || i === 8 ? wrong(r) : right(r)))
    expect(kitty(set, picks)).toBe(500 - 60 - 80)
  })
})

describe('the shipped data file', () => {
  it('has complete, unique rows in one currency', () => {
    expect(transfers.length).toBeGreaterThanOrEqual(150)
    expect(new Set(transfers.map((t) => t.id)).size).toBe(transfers.length)
    expect(new Set(transfers.map((t) => t.currency)).size).toBe(1)
    for (const t of transfers) {
      expect(t.player && t.from && t.to && t.sourceUrl, t.id).toBeTruthy()
      expect(t.feeM, t.id).toBeGreaterThan(0)
      expect(['summer', 'winter'], t.id).toContain(t.window)
      expect(t.clubs, t.id).toEqual(expect.arrayContaining([t.from, t.to]))
      expect(t.verifiedOn, t.id).toMatch(/^\d{4}-\d\d-\d\d$/)
    }
  })
  it('fills a full, correctly banded daily set for every pack, every day for a year', () => {
    for (const p of PACKS)
      for (let d = 0; d < 365; d++) {
        const set = dailySet(poolFor(p.id), addDays('2027-01-01', d), p.id)
        expect(set.map((r) => r.band), `${p.id} day ${d}`).toEqual(DAILY_BANDS)
      }
  })
})
