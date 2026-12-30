# Higher or Lower: Transfer Fees

A mobile-first daily game for CentreGoals. You are a sporting director on deadline day: see one transfer and its fee, call whether the next one cost more or less, and bank money into your transfer kitty.

- **Daily:** 10 deals, the same for everyone, one attempt per day. New set at midnight UK time.
- **Streak:** endless. One wrong call ends the run.
- **Score:** the transfer kitty. A tighter gap between the two fees banks more (£20m, £40m, £60m, £80m). A perfect daily is £500m, called a **Perfect Window**.
- **Packs:** All Deals, January Window, Man Utd, Liverpool, Man City. Each has its own daily set and streak.

Static site: Vite, React, TypeScript. No backend, no sign-up, no cookies.

## Run it

Needs Node 20.19 or newer.

```
cd higher-lower
npm install
npm run dev        # local dev server
npm test           # unit tests: daily seed, pairing, scoring, data file
npm run build      # type-check and build into dist/
npm run preview    # serve the built site locally
```

## Deploy to Cloudflare

`wrangler.jsonc` is set up to serve `dist/` as static assets.

1. Fill in `.env` (see below). The values are baked in at build time.
2. `npx wrangler login` (once).
3. `npm run deploy` builds and uploads. Wrangler prints the live address.

To deploy from GitHub instead: in the Cloudflare dashboard create a Workers project from this repository, set the root directory to `higher-lower`, the build command to `npm run build` and the deploy command to `npx wrangler deploy`. Add the `.env` values as build variables.

Add your own domain under the project's Domains settings.

## Settings

### `.env` (public build settings, no secrets)

| Name | What it does |
|---|---|
| `VITE_SITE_URL` | Full address of the live site, no trailing slash. Needed for the link-preview image on X. |
| `VITE_ANALYTICS_ENDPOINT` | Where events are sent. Empty means analytics is off. Plausible cloud: `https://plausible.io/api/event`. |
| `VITE_ANALYTICS_DOMAIN` | The site name in your analytics account. Defaults to the page's hostname. |

### Game rules: top of `src/game.ts`

| Name | Now | Meaning |
|---|---|---|
| `LAUNCH_DAY` | `2026-12-30` | Daily set #1. **Set this to your launch date.** |
| `RESET_HOUR_UK` | `0` | Hour of the daily reset, UK time. |
| `ROUND_SECONDS` | `10` | Time to answer. |
| `BANK` | `20, 40, 60, 80` | Kitty banked per difficulty band, in millions. |
| `DAILY_BANDS` | two wide, three medium, three narrow, two razor | The difficulty ramp across the 10 deals. |

Changing `DAILY_BANDS` or the data file changes that day's set, and changing `BANK` changes its scores. Do it between days, not while a day is live.

### Brand colours: top of `src/styles.css`

All colours and fonts are CSS tokens (`--bg`, `--panel`, `--text`, `--accent`, `--danger`, `--font-display` and so on). The share card reads the same tokens. The wordmark is text; swap it in `Wordmark` in `src/ui.tsx`. Club colours for the card bands are in `src/clubs.ts`.

### Sponsors: `config/sponsor.json`

Empty, which is how it ships:

```json
{ "site": null, "packs": {}, "sponsoredRound": 5 }
```

Filled in:

```json
{
  "site": { "name": "Acme Bank", "url": "https://example.com", "line": "Deadline day with" },
  "packs": { "liverpool": { "name": "Red Kit Co", "url": "https://example.com" } },
  "sponsoredRound": 5
}
```

- `line` is the wording shown before the name. Leave it out for "Presented by".
- `site` fills four slots: header, the sponsored deal in the daily (deal number `sponsoredRound`), the results screen and the share card.
- `packs` overrides the sponsor for one pack. Pack ids: `all`, `january`, `man-utd`, `liverpool`, `man-city`.
- Slots are text only. There is no logo slot.
- With `site` set to `null` every slot disappears and the layout closes up.

Rebuild and redeploy after a change.

## Analytics

Events go to any service that accepts the Plausible events format. No cookies and no third-party script.

| Event | When | Properties |
|---|---|---|
| `pageview` | Page load | |
| `game_start` | First deal of a game | `mode`, `pack` |
| `round_answer` | Every call | `mode`, `pack`, `round`, `band`, `correct`, `timed_out` |
| `game_complete` | Daily finished or streak ended | `mode`, `pack`, `kitty`, `correct`, `rounds` |
| `share_click` | Share, copy or Post on X | `method`, `mode`, `pack` |
| `return_visit` | First load on a later day | `days_since_first`, `days_since_last` |
| `pack_open` | A pack other than All Deals is opened | `pack` |

Every event also carries the visitor's first-touch `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `utm_term`, and `cohort` (the day they first played).

- **Cost per player from a boosted post:** tag the post's link, for example `?utm_source=x&utm_medium=paid&utm_campaign=jan-launch`. Divide the spend by the number of unique visitors with a `game_start` event and that `utm_campaign`.
- **Day-7 return rate:** unique visitors with `return_visit` where `days_since_first` is 7, divided by unique visitors with `game_start` in the same `cohort`.
- Links shared from the results screen are tagged `utm_source=share`, so organic sharing shows up separately.

In Plausible, register the event names as goals and the properties as custom properties.

## Data

`data/transfers.json` holds 181 transfers. `data/LEDGER.md` says where each came from, what was left out and what could not be verified. **Read the ledger before launch.**

To add or fix a row, edit `transfers.json` and run `npm test`. The tests check that every row is complete and that every pack can fill a correctly ramped daily set for a year.

Row format:

```json
{ "id": "rasmus-hojlund-2023-manchester-united", "player": "Rasmus Højlund", "from": "Atalanta", "to": "Manchester United",
  "feeM": 72, "currency": "GBP", "year": 2023, "window": "summer", "clubs": ["Atalanta", "Manchester United"],
  "sourceUrl": "https://…", "verifiedOn": "2026-12-30" }
```

A new pack is one line in `PACKS` in `src/game.ts`.

## Size

Built on 30 December 2026:

| File | Raw | Gzipped |
|---|---|---|
| JavaScript (React, the game and the data file) | 302 KB | 85 KB |
| CSS | 10 KB | 4 KB |
| Font (Latin subset, one weight) | 22 KB | already compressed |

The JavaScript is under 150 KB as sent over the network, not uncompressed. React alone is about 190 KB uncompressed. If the budget was meant uncompressed, swapping React for Preact is the way to reach it.

## Known limits

- **Data source.** Fees are as reported by Sky Sports, not Transfermarkt. See the ledger.
- **One attempt per day** is kept in the browser. Clearing site data or using another device gives another go. Fixing that needs accounts.
- **Sharing in X's in-app browser** follows the safe route (image share where the browser allows it, otherwise copy text, a Post on X link and a press-and-hold image) but has not been tested inside the real X app.
- **Load time on 4G** has not been measured on a real device. The whole site is about 115 KB over the network.
- **Daylight saving.** The reset follows UK clock time, so the day the clocks change is 23 or 25 hours long.

## Design notes

`docs/DESIGN.md` covers the design decisions and how Phase 2 (leagues, email capture, paid archive, Legends pack) fits.
