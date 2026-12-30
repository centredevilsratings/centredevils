# Design notes

## What was decided, and why

**Visual direction: "Deadline Night".** Dark background, lime and coral accents, oversized numerals, colour-blocked club bands, a burning-fuse timer and a bar-chart result strip. Chosen by the owner from two proposals. No stadium, crowd, pixel art, light blue, photos, crests or league logos.

**The score is a transfer kitty.** Money is the unit football fans already brag in. Each correct call banks a fixed sum for its difficulty band, so a perfect day is always exactly £500m and has a name: a Perfect Window.

**Difficulty is the gap between the two fees.** The smaller fee divided by the larger gives a ratio. Under 0.5 is wide, under 0.75 medium, under 0.9 narrow, the rest razor. The daily runs two wide, three medium, three narrow, two razor. Equal fees are never paired, and no player appears twice in a set.

**The daily set is a pure function of the date, the pack and the data file.** No server picks it. Everyone gets the same set, and yesterday's answers can be shown without storing anything.

**Packs are filters on one data file.** A pack is a name and a test on a row.

**Everything personal stays in the browser.** Progress, best streak and first-visit campaign tags live in local storage. Nothing is sent anywhere unless analytics is switched on, and then only anonymous events.

**Sponsors are text.** One config file drives every slot. Empty slots take no space.

## Phase 2: how it fits

Nothing below is built. The site is already deployed as a Cloudflare Worker with static assets, so each item is an addition to `wrangler.jsonc`, not a move.

### Private leagues by share code

- Needs a small API (a Worker) and a database (Cloudflare D1).
- Tables: `leagues(code, name, created)` and `entries(code, day, pack, player_name, picks)`.
- The browser already stores each day's picks. It would send the picks, not the score. The Worker recomputes the kitty from the picks with the same `dailySet` and `kitty` functions in `src/game.ts`, so a posted score cannot be faked by editing a number.
- A league link is `?league=CODE`. The daily table is a query on `entries` for that code and day.
- Open question for then: names without accounts can be impersonated. A per-device secret stored with the first entry would stop that.

### Opt-in email capture

- A single field on the results screen, off by default, with its own consent line.
- Posts to a Worker that writes to D1 or forwards to the mailing service.
- Keep it separate from analytics so the game stays cookie-free and the events stay anonymous.

### Paid archive of past daily sets

- Any past set can already be rebuilt from its date, so the archive needs no storage.
- It cannot be protected in the browser: the data file and the set logic ship to everyone. A real paywall means moving past-day set generation behind a Worker that checks payment, and no longer shipping the full data file.
- A softer version (a "supporters" archive on the honour system) could ship without that.

### Legends pack

- Add a `status` field to rows (`active` or `retired`) and one line in `PACKS` that filters on it. The other packs then filter to `active`.
- The ledger already lists retired players who were left out (Raphaël Varane, Thiago Alcântara). They are the first rows for this pack.
- Retired players can be added now with `status: "retired"` once the field exists; they will not appear in the current packs.
