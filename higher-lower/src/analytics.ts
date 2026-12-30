import { daysBetween } from './game'
import { load, save } from './store'

// Plausible Events API shape (works with Plausible cloud or self-hosted). No cookies, no script tag.
// Set VITE_ANALYTICS_ENDPOINT (e.g. https://plausible.io/api/event) and VITE_ANALYTICS_DOMAIN to switch it on.
const endpoint: string | undefined = import.meta.env.VITE_ANALYTICS_ENDPOINT
const domain: string = import.meta.env.VITE_ANALYTICS_DOMAIN || location.hostname

let base: Record<string, string | number> = {}

export type Event = 'pageview' | 'game_start' | 'round_answer' | 'game_complete' | 'share_click' | 'return_visit' | 'pack_open'

export function track(name: Event, props: Record<string, string | number | boolean> = {}) {
  if (!endpoint) {
    if (import.meta.env.DEV) console.debug('[track]', name, { ...base, ...props })
    return
  }
  const body = JSON.stringify({ name, domain, url: location.href, referrer: document.referrer || null, props: { ...base, ...props } })
  // a plain-text beacon needs no CORS preflight and survives the page closing
  if (!navigator.sendBeacon?.(endpoint, body)) fetch(endpoint, { method: 'POST', body, keepalive: true }).catch(() => {})
}

/** Call once on load. Remembers how this player first arrived, then reports the visit. */
export function initAnalytics(today: string) {
  let utm = load<Record<string, string>>('utm')
  if (!utm) {
    utm = {}
    const q = new URLSearchParams(location.search)
    for (const k of ['utm_source', 'utm_medium', 'utm_campaign', 'utm_content', 'utm_term']) if (q.get(k)) utm[k] = q.get(k)!
    save('utm', utm)
  }
  const first = load<string>('first') ?? today
  const last = load<string>('last')
  save('first', first)
  save('last', today)
  base = { ...utm, cohort: first } // first-touch campaign and first-play day ride on every event
  track('pageview')
  if (last && last !== today) track('return_visit', { days_since_first: daysBetween(first, today), days_since_last: daysBetween(last, today) })
}
