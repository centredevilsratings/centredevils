# reel-factory

Makes and publishes Instagram reels for **@actorsmessup** and **@acrossthenews** every day with no manual steps.

Each reel is a viral clip from one of the partner pages in `config/sources.yaml`, re-edited in the house
style: black 1080x1920 canvas, sponsor logo at top centre, a tweet-style card carrying the same on-screen
text as the source, the footage underneath, and a researched caption written in our own words.

## Daily schedule (Asia/Kolkata)

| Time | Stage | What happens |
|---|---|---|
| 14:00 | `learn` | Pull views, reach, watch time and shares for every reel published in the last 14 days. |
| 15:00 | `intake` | Read each partner page's recent reels through Business Discovery (metadata only), keep those above 400k views, label topic / hook pattern / format, store in SQLite. |
| 17:00 | `produce` | For each kept trend: fetch its clip, read the on-screen text and footage area from one frame, research the topic (two or more reputable sites, URLs stored), write the caption, render. |
| 20:30 | `qa` | Reject on blocklist hit, text overflowing the card, or a failed ffprobe check. Passing reels are approved. |
| 21:00 to 02:00 | `publish` | Upload to R2, create the container, publish. Evenly spaced per page, live quota checked before every publish. |
| Mon 14:30 | `report` | Weekly markdown report in `reports/`. |

## Setup on a Linux VPS

```bash
sudo apt-get install -y ffmpeg fonts-dejavu-core python3-venv
```

```bash
sudo useradd --system --home /opt/reel-factory reel && sudo mkdir -p /opt/reel-factory && sudo chown reel: /opt/reel-factory
```

Copy this folder to `/opt/reel-factory`, then as the `reel` user:

```bash
cd /opt/reel-factory && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
cp .env.example .env && chmod 600 .env   # then fill it in
```

```bash
sudo cp deploy/systemd/* /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now reel-factory-{learn,intake,produce,qa,publish,report}.timer
```

`systemctl list-timers 'reel-factory-*'` shows the next runs; `journalctl -u 'reel-factory@*'` shows the logs.
The timers carry their own timezone, so the server clock can stay on UTC.

### What you need

- An Anthropic API key (`ANTHROPIC_API_KEY`).
- For each page: the Instagram professional account ID and a long-lived token with `instagram_basic`,
  `instagram_content_publish`, `instagram_manage_insights` and `pages_read_engagement`. A system-user token does not expire.
- A Cloudflare R2 bucket that is publicly readable at `R2_PUBLIC_BASE_URL` (Instagram downloads the video from there).

## Configuration

| File | Holds |
|---|---|
| `config.yaml` | Pages and `daily_target`, views threshold, model, render limits, sponsor logo size and position, `auto_approve`, publish window. |
| `config/sources.yaml` | Partner pages per page. The current split is a first guess. |
| `config/blocklist.txt` | Terms that reject a reel (topic, on-screen text or caption). |
| `config/sponsor.png` | Sponsor logo drawn on every frame. |
| `.env` | All secrets. Tokens travel in request headers only and are never logged. |

## Running by hand

```bash
set -a; . ./.env; set +a
```

```bash
python -m reel_factory --dry-run all
```

`--dry-run` runs every stage for real (intake, research, render, QA) and then, instead of uploading and
publishing, logs the live quota and the time each approved reel would go out. Single stages work the
same way: `python -m reel_factory intake`, `produce`, `qa`, `publish`, `learn`, `report`.

To post a single reel straight away, outside the nightly window:

```bash
python -m reel_factory now actorsmessup
```

It makes one reel for that page if none is waiting and publishes it at once, with the same KILL and quota
checks. Add `--dry-run` to stop just before the upload.

To make that reel from a clip file of your own instead of a source page's clip:

```bash
python -m reel_factory --dry-run now actorsmessup --clip /path/to/clip.mp4 --about "An extra forgets his only line"
```

`--about` is one line on what the clip shows; it becomes the research topic. The clip's own on-screen text is
still kept as the hook. The file is only read, and nothing is fetched from Instagram. Look at the render under
`data/renders/`, then run the same command without `--dry-run` to post it.

## Controls

- **Quota guard.** Before every publish the job reads `content_publishing_limit` and stops a page at the
  live quota. `daily_target` is a second, lower cap. Neither can be exceeded.
- **KILL switch.** `touch KILL` in this folder (or in the git root above it) halts publishing at once,
  including a reel whose upload Instagram is still processing. Delete the file to resume.
- **QA gate.** With `auto_approve: false`, passing reels wait as `qa_passed` until
  `python -m reel_factory approve <reel_id>`.
- **Retries.** Graph calls back off exponentially on network errors, 429/5xx and transient errors; a reel
  that still fails is marked `failed` with the reason and the queue moves on.
- **Retention.** R2 objects and local renders older than 7 days are deleted at the start of each publish run.

## How the visuals work

- Intake never requests `media_url`, so it cannot download anything.
- `produce` asks Business Discovery for the clip URL of each kept reel, downloads it to a temp file, and
  deletes it as soon as the render is done. Only the official API is used. Meta leaves `media_url` out for
  media it has flagged for copyright (licensed music is the common case); those reels are rejected as
  `source clip not available from the API`.
- Claude reads one frame of the clip and returns the headline text and the rectangle holding the actual
  footage. The text goes on our card unchanged; the rectangle is cropped out so the source's own layout does
  not appear under ours. A clip with no on-screen text gets a hook written from the research.
- Clips shorter than 8s are looped, longer than 50s are cut, silent clips get a silent AAC track.

This rests on the agency's licence and the partner pages' permission to reuse their reels. Permission from
a page covers what that page owns; footage it took from film or TV needs the licence to cover it too.

## Learning loop

`learn` stores metrics per reel. `produce` then takes the top 10% of each page's reels by views and makes
trends with the same format or hook pattern first; when it has to write a hook itself, those winning
hooks are given to Claude as tone references. The weekly report lists totals, top reels, winning patterns
and rejection reasons.

## Tests

```bash
python -m pytest
```

Covers the renderer (real ffmpeg: output spec, logo and card on every frame, loop/cut, crop, overflow),
the quota guard (live quota, daily target, spacing, KILL, dry run, cleanup), the QA gate, the Claude
response handling, the learn stage, and one end-to-end run with fake APIs.

## Known limits

- The Graph and Anthropic calls have not been run against the live APIs from the build environment, and
  Meta's documentation could not be reached to confirm field names. `view_count`, `media_url`, the insights
  metrics and `graph_api_version` are the first things to check on the first dry run; the metric names and
  API version are in `config.yaml`.
- Business Discovery exposes no video duration, so the stored trend `length` is the caption length in words.
- Each reel costs three Claude calls (one with web search, one with an image). At 200 reels a day that
  adds up; `llm.model` and `llm.effort` are the knobs. Claude Opus 5.6 needs 30-day data retention on the
  Anthropic account. Requests opt in to server-side fallback, so a safety decline is retried on another model.
- The publishing API cannot set Instagram's paid-partnership label. `sponsor.caption_tag` adds `#ad` to
  every caption instead; gambling promotion also needs Meta's written permission and is restricted by
  law in several countries, India included.
