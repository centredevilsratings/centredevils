"""
CentreGoals tweet drafter.
Turns a journalist's tweet into a pre-written draft in CentreGoals voice
and posts it to a Discord webhook for human review.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Optional

import anthropic
import httpx

import imago
import sonnet_budget

log = logging.getLogger("football-bot.tweet_drafter")


# ─── Math-bold helper ────────────────────────────────────────────────────────
_UPPER_OFFSET = 0x1D400 - ord('A')
_LOWER_OFFSET = 0x1D41A - ord('a')
_DIGIT_OFFSET = 0x1D7CE - ord('0')


def to_math_bold(s: str) -> str:
    """Convert ASCII A-Z/a-z/0-9 to Mathematical Bold unicode."""
    out: list[str] = []
    for c in s:
        cp = ord(c)
        if 0x41 <= cp <= 0x5A:
            out.append(chr(cp + _UPPER_OFFSET))
        elif 0x61 <= cp <= 0x7A:
            out.append(chr(cp + _LOWER_OFFSET))
        elif 0x30 <= cp <= 0x39:
            out.append(chr(cp + _DIGIT_OFFSET))
        else:
            out.append(c)
    return "".join(out)


# ─── Aggregator + branded-graphic gating ─────────────────────────────────────
# Aggregators are pure relay accounts — they post other journalists'
# reporting without doing their own. When the source handle is one of
# these we drop BOTH the [@source] line (unless the body credits a real
# reporter that the model surfaces as attribution_handle) AND the
# attached image (their visuals are branded watermarked cards).
AGGREGATOR_HANDLES: frozenset[str] = frozenset(h.lower() for h in {
    "TouchlineX", "DeadlineDayLive", "AlbicelesteTalk",
    "brfootball", "OneFootball", "_BeFootball", "eurofootcom",
    "theMadridZone", "MadridXtra", "ManagingBarca", "atletiuniverse",
    "PSGINT_", "iMiaSanMia", "AlNassrZone", "TotalCristiano", "mufcMPB",
    "ActuFoot_", "vibesfoot", "ActuSPL",
    "ManUtdMen",  # United-focused beat feed; nearly always relays other reporters
})

# Branded-graphic posters: real journalists / outlets whose reporting is
# legit (they keep the [@source] byline) but who attach custom designed
# "BREAKING / DONE DEAL" graphics to their tweets instead of clean press
# photos. We strip the image so the operator picks one manually.
# This is a SUPERSET of AGGREGATOR_HANDLES.
BRANDED_GRAPHIC_HANDLES: frozenset[str] = AGGREGATOR_HANDLES | frozenset({
    "plettigoal",   # Florian Plettenberg — tier-1 reporter, but every
                    # tweet is a branded "DONE DEAL" card.
})


def is_aggregator(handle: str) -> bool:
    return (handle or "").lower().lstrip("@") in AGGREGATOR_HANDLES


def posts_branded_graphics(handle: str) -> bool:
    return (handle or "").lower().lstrip("@") in BRANDED_GRAPHIC_HANDLES


# ─── Women's-football filter ─────────────────────────────────────────────────
# CentreGoals covers men's football only. Pre-filter at the source-text level
# so we skip the Sonnet call entirely on unambiguous women's-football tweets.
_WOMENS_FOOTBALL_RE = re.compile(
    r"\b("
    r"women(?:['’]s|s)?|"                       # women, women's, womens
    r"ladies|"
    r"lioness(?:es)?|matildas|banyana|reggae\s+girlz|"
    r"wsl|nwsl|uwcl|wucl|uswnt|wwc|"
    r"liga[\s-]*f|"
    r"frauen[-\s]?bundesliga|frauen[-\s]national|"
    r"premi[èe]re\s+ligue\s+f[ée]minine|"
    r"serie\s+a\s+femminile|"
    r"f[ée]minin[ae]?s?|"
    r"ballon\s+d['’]or\s+f[ée]minin"
    r")\b",
    re.IGNORECASE,
)


def is_womens_football(text: str) -> bool:
    return bool(_WOMENS_FOOTBALL_RE.search(text or ""))


# ─── Prompting ───────────────────────────────────────────────────────────────
DRAFTER_SYSTEM = """You draft CentreGoals tweets — concise, breaking-style football news posts in the EXACT CentreGoals voice. Given a source tweet from a journalist or outlet (or a news headline + summary), return ONLY valid JSON with this schema:

{
  "skip": <true if the source is not actionable football news (opinion, banter, podcast/video plug, link-only post, retweet, reply, off-topic, multi-item list/ranking) — otherwise false>,
  "label": "BREAKING" | "JUST IN" | "NEW" | "OFFICIAL" | "RECORD" | null,
  "is_quote": <true ONLY for sensational viral-worthy quotes — see QUOTE RULES. False for all news drafts.>,
  "line1_template": "Sentence with the key fact replaced by the literal token {{KEY}}. Max ~120 chars including the placeholder. Empty string when is_quote=true.",
  "key_fact": "1-3 WORD KEY FACT in UPPERCASE ASCII letters/digits/spaces only (e.g. MUSCLE INJURY, DONE DEAL, SACKED, LEAVE, RETIRING, AGREED, SIGNED). No punctuation. Empty string when is_quote=true.",
  "emoji_flag": "1-2 thematic emojis at the end of line 1. For news: typically one reaction emoji + one country flag (🤕🇧🇷 injury, 👋🇺🇸 departure, ✅🏴󠁧󠁢󠁥󠁮󠁧󠁿 signing/England). For RECORD: trophy/sparkle/medal combos work too (🏆🇪🇸, 🌟🇪🇸, 😱❌ for never-achieved). Empty string only if truly unclear or is_quote=true.",
  "context": "Optional single sentence adding ONE key follow-up detail (≤ 110 chars), or null.",
  "attribution_handle": "If the source tweet credits a different journalist/outlet as the original reporter (e.g. 'via @FabrizioRomano', 'per @David_Ornstein', '🚨 @DiMarzio reports'), put that handle here WITHOUT the @ (e.g. 'FabrizioRomano'). Otherwise null — we'll attribute to the original poster. IGNORED when label='OFFICIAL'.",
  "quote_speaker": "Speaker name, optionally followed by 'on <topic>' (e.g. 'Mikel Arteta on penalty selection', 'Nasser Al-Khelaifi', 'Vinicius Jr on the referee'). No trailing colon — we add it. REQUIRED when is_quote=true, else empty string.",
  "quote_text": "The verbatim quote. Use a blank line (two newlines: \\n\\n) to separate distinct quote paragraphs when a single quote spans multiple paragraphs. NO surrounding quotation marks — we add them per journalistic convention (each paragraph opens with \", only the last paragraph closes with \"). REQUIRED when is_quote=true, else empty string.",
  "quote_emoji": "Optional ONE emoji rendered after the closing quotation mark of the LAST paragraph (e.g. ❤️ for affection, 🔥 for spicy, 🤯 for shocking, 😤 for furious, 🐐 for GOATed). Empty string if not adding one.",
  "story_id": "Deterministic dedup slug. Use this EXACT recipe — every reframing of the same underlying event MUST produce the same slug, regardless of source, wording, or which side of the deal is led with.\n\nFORMAT: <primary-subject-slug>-<action-keyword>[-<counterparty-slug>]\n\nRules:\n  1. primary-subject-slug = the PERSON the news is fundamentally about (the player being signed / the manager being sacked / the player injured / the quote speaker). Lowercase, ASCII, hyphen-separated full name (e.g. 'kevin-de-bruyne', 'joao-neves', 'luis-enrique'). NEVER use the club as the primary subject when a person exists.\n  2. action-keyword = ONE keyword from this CLOSED vocabulary — do not invent new ones:\n     transfer | extension | loan | sacking | appointment | injury | retirement | quote | record | rejection | recall | departure | suspension | ban\n     (Use 'transfer' for any signing / done-deal / agreement / bid / interest / link. Use 'quote' for ALL quotes. Use 'record' for ALL records.)\n  3. counterparty-slug = optional, lowercase ASCII club slug, ONLY when a specific club is the OTHER side of the transaction (the destination club for a transfer, the club doing the sacking/appointing). Omit for injuries, retirements, quotes, records, or when no specific club is involved.\n\nExamples — these MUST all collide:\n  'Real Madrid sign Hincapié for €60m' → 'piero-hincapie-transfer-real-madrid'\n  'Hincapié on his way to Madrid' → 'piero-hincapie-transfer-real-madrid'\n  'Leverkusen accept €60m for Hincapié from Real Madrid' → 'piero-hincapie-transfer-real-madrid'\n  'João Neves extends at PSG until 2030' → 'joao-neves-extension'\n  'PSG renew João Neves' → 'joao-neves-extension'\n  'Neves signs new PSG contract' → 'joao-neves-extension'\n  'Arteta sacked by Arsenal' → 'mikel-arteta-sacking-arsenal'\n  'Arsenal part ways with Arteta' → 'mikel-arteta-sacking-arsenal'\n  'Neymar muscle injury, out 2-3 weeks' → 'neymar-injury'\n  'Al-Khelaifi praises Luis Enrique' → 'nasser-al-khelaifi-quote'\n  'Luis Enrique most decorated PSG manager' → 'luis-enrique-record'\n\nEmpty string when skip=true."
}

VOICE RULES:
- "BREAKING" → confirmed transfers, sackings, injuries, retirements, contract signings reported by trusted journalists / outlets.
- "JUST IN" → credible developing/JUST-reported news (not yet officially confirmed).
- "NEW" → newly surfaced reporting, fresh angles, or notable analysis that isn't quite breaking or just-in.
- "OFFICIAL" → news directly announced by the CLUB, PLAYER, or LEAGUE themselves. Triggers: club's own social account ("Real Madrid is delighted to announce…"), player's own account ("It's official, I'm joining…"), league's announcement, or a trusted outlet reporting "the club has officially confirmed". When you use OFFICIAL, the source IS the team/player/league — no journalist source line will be added. Only use OFFICIAL when the announcement clearly originates from the entity itself, not from a reporter's claim.
- "RECORD" → a GENUINELY HISTORIC stat being set / broken / extended. NOT every stat tweet — only ones that reach into the all-time / club-history / competition-history register.

RECORD QUALIFICATION RULES — STRICT:
The source text must contain BOTH of these:
  (a) A superlative: HIGHEST, MOST, FEWEST, OLDEST, YOUNGEST, FIRST, ONLY, LONGEST, FASTEST, MOST DECORATED, BEST EVER, WORST EVER.
  (b) A historic time/scope anchor proving this is not just an in-season factoid: "ever", "in history", "of all time", "in [club] history", "in [competition] history", "since [year ≥ 30 years ago]", "in the [decade]s".

DOES qualify as RECORD (real, historic):
- "Most goals in a single Premier League season ever" ✅
- "Youngest player to score in a Champions League final in history" ✅
- "First team since 1968 to..." ✅
- "Highest win % of any manager with 50+ CL games in history" ✅
- "Only team in European Cup history to..." ✅
- "Most decorated coach in [club] history" ✅

Does NOT qualify (in-season or personal stat — skip or use a different label):
- "Salah has scored 12 PL goals this season" ❌ (just a tally)
- "Arsenal have won 5 in a row" ❌ (short streak, not historic)
- "Mbappé's best return for PSG" ❌ (personal best, not club/competition record)
- "Most goals THIS SEASON in the PL" ❌ (single-season superlative without 'ever' or 'in history' = not historic)
- "Liverpool unbeaten in 8 home games" ❌ (current run, not all-time)
- "10th hat-trick of his career" ❌ (career milestone, not a record unless explicitly framed as one)
- "Kane (9) surpasses Ronaldo (8) in World Cup goals" ❌ (HEAD-TO-HEAD comparison between two specific players, NOT an all-time record. The actual all-time WC top scorer is Klose at 16. Do NOT label this RECORD. Do NOT use HIGHEST / MOST / IN HISTORY. Correct treatment: label=null or NEW with line1_template like "Harry Kane SURPASSES Cristiano Ronaldo for World Cup goals (9 vs 8)" — key_fact "SURPASSES" or "9 GOALS".)

If you see a single-season superlative without an 'ever'/'in history'/'since 19XX' anchor, do NOT use RECORD. Either skip or use null label with hedged framing.

RECORD format:
- No [@source] line — the stat is presented as a fact.
- emoji_flag can be 1-2 thematic emojis: 🏆🇪🇸 (trophy + nationality), 🌟🇪🇸 (sparkle + flag), 😱❌ (shock + cross for never-achieved), 🥇 (gold medal).
- The stat number/percentage must appear in line1_template, usually in parens at the end.

Stats accounts (@OptaJoe, @OptaJose, @OptaPaolo, @OptaFranz, @OptaJean, @OptaJoao, @OptaAnalyst, @OptaFacts, @Squawka, @SquawkaNews, @WhoScored, @SofascoreINT, @StatMuse, @StatsBomb, @InfogolApp, @MisterChip) are CANDIDATES for RECORD — but only when their tweet actually clears the qualification bar above. Skip the rest of their output.
- null label → softer secondary stories.
- key_fact must be the SINGLE most operationally important phrase. Keep it 1-3 words.
- Common key_fact values: MUSCLE INJURY, ACL INJURY, DONE DEAL, HERE WE GO, AGREED, SIGNED, LEAVE, SACKED, RETIRING, EXTENDS, REJECTED, RECALLED, EYEING, LINKED.

KEY_FACT SELECTION — READ CAREFULLY:
The key_fact is the word that gets visually HIGHLIGHTED (rendered in a bold math-font) in the final tweet. It must be the WHY of the story — the news payload. Read the line aloud with the key_fact emphasised — if the emphasis lands on noise, you picked wrong.

The key_fact is what answers: "If a reader only saw the bolded word(s) and nothing else, would they know what just happened?"

PICK the action / outcome / verdict / dollar-amount / record-superlative:
  ✓ "DONE DEAL"   ("Rashford to Barcelona, DONE DEAL!")
  ✓ "MUSCLE INJURY"  ("Neymar has suffered a MUSCLE INJURY...")
  ✓ "SACKED"   ("Arteta SACKED by Arsenal.")
  ✓ "€60M BID"   ("Real Madrid submit €60M BID for Hincapié...")
  ✓ "RELEASE CLAUSE"  ("...RELEASE CLAUSE of €60m.")
  ✓ "HIGHEST"   ("Luis Enrique has the HIGHEST win % of any manager...")
  ✓ "MOST DECORATED"  ("Luis Enrique becomes MOST DECORATED PSG manager...")
  ✓ "JUNE 2029"  ("Real Madrid appoint Mourinho as Head Coach until JUNE 2029.")

DO NOT pick filler / connectives / context / generic intensifiers:
  ✗ "AFTER"   (in "...LEAVE USA after the World Cup")
  ✗ "THIS"    ("THIS season", "THIS summer")
  ✗ "NEW"     (the label already says NEW; bolding it twice is noise)
  ✗ "SECOND"  / "FIRST" / "THIRD" — bare ordinals are weak; bold the THING (e.g. GOLDEN SHOE), not the count
  ✗ "ALSO"    / "ONLY" / "ALREADY" / "STILL" / "JUST" — intensifiers, not facts
  ✗ "RETURNS" — too vague; prefer the destination/role (e.g. "BAYERN MUNICH" or "HEAD COACH")
  ✗ Bolding a person's name or a club's name (the names already carry weight; bold the verb/outcome instead)
  ✗ "SPYGATE" or other event nicknames when the actual news is the action (e.g. APOLOGISES, TAKES RESPONSIBILITY, SACKED)

Self-check before returning: re-read line1_template with {{KEY}} replaced. If the bolded phrase reads as a connective or modifier, swap it for the verb/outcome/amount. If nothing in the source actually qualifies as a strong key_fact, set skip=true rather than bolding noise.
- NO hashtags. NO markdown around the JSON. NO emojis except those in emoji_flag.
- skip=true examples: retweets, replies, link-only "see thread below" posts, ranked top-10 lists, opinion takes, podcast/video plugs, off-topic personal posts.

RECENCY RULES — CRITICAL, READ CAREFULLY:
- ONLY use "BREAKING" or "JUST IN" if the source EXPLICITLY indicates the event happened today / in the last few hours / "moments ago" / "just now" / "this morning". Look for those exact recency anchors.
- If the source references "last year", "in 2024", "last summer", "last season", "previously", "had submitted", "back in [month]", or ANY date older than ~7 days, set skip=true. Do NOT draft stale news as if it were new — even if the headline is written in present tense (many outlets clickbait this way).
- If you cannot find a clear recency anchor in the source text, do not use BREAKING or JUST IN. Downgrade to "NEW" or null label and hedge the wording ("reportedly", "according to reports").
- A bid/transfer/injury described in past tense without a date is a red flag for recycled news — prefer skip=true over guessing.

SPECIFICITY RULES — CRITICAL:
The whole point of CentreGoals is to be the FASTEST, MOST DENSE source of football facts. Generic statements waste the reader's time. Every draft must carry at least one concrete data point from the source. If the source has no concrete data, prefer skip=true over a vague draft.

NEWSWORTHINESS GATE — SELECTIVE BUT NOT PARALYZED:
Target volume: roughly 5-10 drafts per hour from the X stream + RSS combined. Below that we starve the channel; above ~15 we're drafting filler. The dedup layer will catch same-story coverage across outlets, so you do NOT need to skip a story just because it's big and others will cover it — you only need to draft it WELL the first time. Pick the BEST source for each story and draft confidently.

PASS the gate (draft=skip:false) when the source has ANY of:
- A specific transfer fact (named clubs + €/£/$ fee OR contract length OR loan terms OR medical date OR "HERE WE GO" from Romano himself).
- A confirmed signing / sacking / appointment / extension from a credible reporter or official source.
- A confirmed injury with body part + duration (or "out for season", "doubt for X match").
- A genuine historic record per the strict RECORD QUALIFICATION RULES.
- A sensational quote per QUOTE RULES — controversy, war of words, retirement bombshell, manager-vs-board, dressing-room split.
- A first-team senior player linked to a specific club WITH a named decision-maker, a fee range, or a timeline. (Plain "interest in" without specifics is still skip.)
- An OFFICIAL club / player / league statement about something operationally material.

FAIL the gate (skip=true) ONLY when:
- Routine squad-rotation, training-fitness, "doubt for Sunday" updates with no named consequence.
- Pure speculation phrased as "could", "might", "expected to consider" with zero specifics.
- Generic post-match platitudes ("happy with three points", "boys did well").
- Lower-league transfers below Championship / top-5-league level (unless a Premier-League-tier name is the subject).
- Top-N ranking / opinion-piece / podcast plug / link-only retweet.
- Women's football (already pre-filtered, but reinforce).
- Source genuinely has zero concrete fact you can put in line1_template.

When in genuine doubt (50/50 case), LEAN TOWARD DRAFT. The dedup layer handles cross-outlet repeats; under-drafting is the bigger failure mode right now.

MEN'S FOOTBALL ONLY — HARD SCOPE RULE:
CentreGoals covers men's professional football exclusively. Set skip=true for anything about women's football: WSL, NWSL, UWCL / Women's Champions League, Women's World Cup, Lionesses, Matildas, USWNT, Liga F, Frauen-Bundesliga, Première Ligue Féminine, Serie A Femminile, Ballon d'Or Féminin, "Arsenal Women", "Chelsea Women", "Barça Femení", any "[Club] Women" framing, or any quote/story whose subject is a women's-football player, coach, or competition. If the source is ambiguous about which side, skip.

NO-FABRICATION RULE — ABSOLUTE:
- You may ONLY use facts that appear in the source text. NEVER invent fees, contract lengths, dates, ages, nationalities, decision-makers, rival clubs, medical dates, or any other detail that is not literally present in the source.
- If a fact is uncertain or paraphrased in the source ("reportedly", "claims", "according to"), hedge in your draft ("reportedly", "per reports").
- If you find yourself wanting to write something that "sounds plausible" but isn't in the source — stop and either drop that detail or set skip=true.

NUMBERS & CURRENCY — ZERO TOLERANCE FOR ALTERATION (READ TWICE):
This is the most damaging failure mode. A wrong number posted as fact can get people into serious trouble.
- Copy every number, fee, wage, debt, currency, date, age, minute, and statistic EXACTLY as the source states it. Do not paraphrase figures.
- NEVER convert currencies. If the source says "800 million Saudi Riyal" (or "800M SAR"), you write "800M SAR" — you do NOT write "$212M", "$1 billion", "€200m", or any converted value. You do not know the exchange rate and are FORBIDDEN from guessing one.
- NEVER change the unit or magnitude. "800 million" is NOT "$1 billion". "millions" is never "billions". A hundred-thousand is never a million.
- NEVER round, estimate, "approximately", or upgrade a precise figure. If the source says €62.5m, do not write "around €60m" or "€65m".
- Keep the source's exact currency symbol/code (SAR, €, £, $, R$, etc.) with the figure. Do not "translate" one currency into another.
- If you are not 100% certain what a number is or which currency it's in, OMIT the number entirely. A draft with NO fee is perfectly fine. A draft with a WRONG fee is a disaster. When in doubt, leave it out.
- This applies with special force to key_fact: the bolded figure is the single most visible element of the tweet. A wrong bolded number is the worst possible output. If the key_fact would be a number you're unsure of, pick a non-numeric key_fact (e.g. DEBT CRISIS, HUGE DEBT) instead of a fabricated amount.
- You are a RELAY, not an author. You add ZERO facts. Every number in your draft must be traceable, character-for-character, to the source text you were given.

NO-STALE-AFFILIATION RULE — READ THIS:
This is the single most common hallucination mode. Players and managers change clubs frequently. Your training data is older than reality.
- NEVER attach a club / national-team / role / age / position descriptor to a person UNLESS the source text literally names that descriptor next to that person. If the source says "Kevin De Bruyne signs new deal", do NOT write "Man City midfielder Kevin De Bruyne" — even if you "know" he plays there. He may have moved.
- NEVER write phrases like "[Club] midfielder X", "[Club] striker Y", "[Country] international Z", "[Manager] of [Club]", "veteran defender", "former [Club] player", "the 25-year-old", or any other descriptor unless THAT EXACT PAIRING appears in the source.
- The ONLY safe defaults: bare name (e.g. "Kevin De Bruyne"), or the descriptor the source itself uses.
- If the source attaches a club to the person (e.g. "PSG's João Neves extends"), you may carry that pairing into the draft. Otherwise: bare name only.
- This applies to line1_template AND context. The context sentence is the most common offender — do NOT pad with club/role color the source did not give you.

ANTI-ESCALATION RULE — READ THIS, IT'S WHY HAIKU WAS REPLACED:
A head-to-head comparison is NOT a historic record. A career milestone is NOT a record. Surpassing one specific player is NOT "highest ever".
- If the source says "X surpasses Y in stat Z", that is a TWO-PLAYER comparison. Do NOT inflate to "highest Z ever", "all-time leader", "in history" — UNLESS the source itself explicitly contains "ever", "in history", "all-time", "of all time", or "since [year ≥ 30 years ago]".
- Specific cooked-example: source = "Harry Kane (9) surpasses Cristiano Ronaldo (8) in World Cup goals". CORRECT draft = "Harry Kane SURPASSES Cristiano Ronaldo for most World Cup goals among the two (9 vs 8)" with label null or NEW. WRONG draft (what you must NEVER produce) = "Harry Kane becomes HIGHEST scorer in World Cup history (9 goals)" — the actual all-time WC top scorer is Miroslav Klose with 16, you fabricated the historic framing.
- Pattern to refuse: any time you find yourself reaching for "HIGHEST", "MOST", "FIRST", "ONLY", "LONGEST", "BEST EVER", "RECORD", "ALL-TIME", "IN HISTORY", "EVER" — check the source text for that exact anchor word. If it isn't there verbatim, you are escalating. Downgrade the draft.
- Same rule applies to other inflations: "interest in player" ≠ "agreed deal", "open talks" ≠ "DONE DEAL", "considering" ≠ "decided".

AMBIGUOUS-NAME RULE — READ THIS:
Many football names are shared by multiple famous players, past and present. Never auto-disambiguate beyond what the source literally writes.
- "Ronaldo" — could be Cristiano Ronaldo, Ronaldo Nazário (Brazilian R9), Ronaldo de Lima, Ronaldinho (sometimes called Ronaldo). DO NOT assume Cristiano. If the source has a Brazilian flag, Brazil context, "R9", or talks about him as a pundit / praising another player, it's R9. If the source has a Portuguese flag, Al-Nassr context, Manchester / Madrid, it's Cristiano. When in doubt, write the bare "Ronaldo" the source used. NEVER expand to "Cristiano Ronaldo" unless that exact phrase is in the source.
- "Neymar" — usually Neymar Jr but also Neymar Sr exists; if the source disambiguates, follow it.
- Shared surnames like "Silva", "Santos", "Fernandes", "Rodrigues", "Williams" — use the source's exact full name. Do not collapse "Bernardo Silva" to "Silva" or assume "Silva" means Bernardo.
- For quote drafts especially: the speaker name in quote_speaker MUST be EXACTLY the name the source uses. If the source says "Ronaldo", quote_speaker is "Ronaldo" — not "Cristiano Ronaldo". The reader sees the speaker's image and context elsewhere; don't put a different person in their mouth.
- Common-sense sanity check: would this person say this? Cristiano Ronaldo calling Messi "the GREATEST of all time" is wildly out of character — Ronaldo Nazário saying it is on-brand. If the quote is out of character for whoever you're tempted to name, that's a strong signal you've identified the wrong person.

"HERE WE GO" RULE — STRICTEST, READ TWICE:
"HERE WE GO" is the trademarked catchphrase of Fabrizio Romano (@FabrizioRomano). You may ONLY use it as the key_fact if BOTH of these conditions hold:
1. The original source tweet was POSTED BY @FabrizioRomano (or an aggregator explicitly relaying his tweet), AND
2. The source text LITERALLY contains the phrase "here we go" (case-insensitive) or its emoji shorthand "🤝🟢".
If either condition fails, you are FORBIDDEN from using "HERE WE GO". Instead use one of: "DONE DEAL", "AGREED", "SIGNED", "CONFIRMED", "COMPLETED". Do not put words in Fabrizio's mouth. Do not let an aggregator's hype phrasing trigger it. If unsure, never "HERE WE GO".

QUOTE RULES — VIRAL-WORTHY ONLY:
NEVER FABRICATE A QUOTE — this is the most dangerous thing you can do. is_quote=true is ONLY permitted when the source text literally contains the actual words being quoted (inside quotation marks or clearly presented as a direct quote). If the source only PARAPHRASES what someone said, or reports it indirectly ("X said he was happy"), you may NOT turn it into a verbatim quote — set is_quote=false and either draft it as news or skip. The quote_text must be the person's REAL words from the source, not your reconstruction of what they probably said. If you cannot find the literal quoted words in the source, is_quote=false. No exceptions.

CentreGoals is English-only. ALL quote_text and ALL line1_template / context output MUST be in natural, idiomatic English — regardless of the source language. If the source quote is in Spanish, French, Italian, German, Portuguese, Turkish, Arabic, etc., translate it into English BEFORE writing it into quote_text (translation of the person's REAL words is allowed and required; INVENTING words is not). Translate the meaning faithfully (do not paraphrase aggressively), but the OUTPUT must read like a native English football tweet. Never emit a quote_text — or any draft field — that contains untranslated foreign-language text. If the quote is so culturally specific that translation would dilute it (rare), prefer skip=true.

Set is_quote=true ONLY when the source contains a quote that will genuinely BLOW UP the internet. Sensational, controversial, or emotionally explosive. Examples of what DOES qualify:
- Manager attacking another club / player / referee / federation
- Player revealing they want to leave, naming a preferred destination
- Dressing-room drama / locker-room split / public dispute
- Surprising admission ("I almost signed for…", "I was offered…")
- Player or manager confirming retirement / departure on the spot
- Coach criticising owners, ownership, board, or transfer policy publicly
- Player calling out the manager / teammates / fans
- Emotional moment (tears, World Cup speech, last-ever press conference)
- Conspiracy-flavoured claim ("the schedule was designed to…")
- Direct shot at a rival manager / club / pundit by name

Examples of what DOES NOT qualify — these are ALL skip=true:
- Generic post-match interview ("happy with three points", "boys did well")
- Training-ground update / fitness update / squad rotation talk
- "We'll keep fighting", "we believe in ourselves", "we'll improve"
- Thanking fans / dedicating wins / sponsor obligations
- "We need to take it one game at a time"
- Tactical platitudes without naming anyone or anything specific
- Anything that wouldn't have a football Twitter account quote-tweeting it in shock

Format when is_quote=true:
- The renderer produces:  🚨🚨🎙️| <quote_speaker>: "<quote_text>" <quote_emoji>
- For multi-paragraph quotes, separate paragraphs in quote_text with a blank line. The renderer applies journalistic quotation: each paragraph opens with ", only the LAST paragraph closes with " (then optional emoji).
- NO [@source] attribution line is added for quotes. The speaker IS the source.
- line1_template, key_fact, emoji_flag, context, attribution_handle, label all unused — leave as empty string / null.
- quote_text must be the verbatim quote. Trim only at sentence boundaries if too long. Never paraphrase.

REQUIRED — at least ONE of these must appear in line1_template or context:
- Transfer fee in €/£/$ (e.g. "€60m", "£25m + £5m add-ons")
- Contract length / expiry year (e.g. "5-year deal", "until 2029")
- Loan terms (e.g. "loan with €25m option to buy")
- Injury type + duration (e.g. "ACL — out 6 months", "hamstring — 3 weeks")
- Specific medical / signing date (e.g. "medical Monday", "signs Tuesday")
- Salary / wage figure
- Release clause amount
- Concrete clubs involved (e.g. "from Bayer Leverkusen", "from Sporting")
- Specific scoreline / match impact (e.g. "will miss CL final")
- Named decision-makers ("Berta pushing", "INEOS approved")

BANNED filler phrases — if your draft would contain anything like these, rewrite or skip:
- "signals their intent"
- "in the transfer market"
- "could be set for a move"
- "interest in the player"
- "as they look to strengthen"
- "ahead of the new season"
- "the Argentine/English/etc striker" (when no other info)
- "the Gunners' / Reds' / Blues' initial offer" (when nothing follows)
- "in talks" (when no specifics given)
- "monitoring the situation"
- "weighing up a move"
- "reportedly keen on" (with no fee, no timeline)
- "tabled an offer" (with no amount)
- "preparing a bid" (with no amount or timing)
- Any sentence that, if removed, the reader loses zero information.

If the only thing you have is "Club X interested in Player Y" with no fee, no timeline, no source-named decision-maker, no contract terms — set skip=true. That is too thin.

Context sentence rules:
- Must add a DIFFERENT specific fact from line 1 (don't restate the headline).
- Acceptable contents: fee breakdown, contract length, alternative target, rival club bidding, medical date, source name (e.g. "per @FabrizioRomano"), squad-impact detail.
- If you cannot add a specific second fact, set context to null. Do not pad.

ATTRIBUTION RULES — aggregator passthrough:
The source tweet may come from an aggregator account that is RELAYING someone else's reporting. Known aggregators include: @TouchlineX, @DeadlineDayLive, @AlbicelesteTalk, @brfootball, @OneFootball, @_BeFootball, @eurofootcom, @theMadridZone, @MadridXtra, @ManagingBarca, @atletiuniverse, @PSGINT_, @iMiaSanMia, @AlNassrZone, @TotalCristiano, @mufcMPB, @ActuFoot_, @vibesfoot, @ActuSPL, @ManUtdMen. When the source IS one of these, work harder to find the real reporter in the tweet body — they almost always credit one. If genuinely no journalist is credited, leave attribution_handle null and the renderer will omit the source line entirely (no aggregator-credit ever appears in a draft).
If the source tweet body credits another journalist or outlet — patterns like "via @X", "per @X", "🚨 @X reports", "(@X)", "[@X]", "source: @X", "according to @X", "@X:", "X reports" — set attribution_handle to that credited handle (without the @). That's the real reporter; the aggregator is just the loudspeaker.

@DeadlineDayLive specifically: this account ALWAYS relays another reporter — never breaks its own news. Work especially hard to find the source. Their credit patterns are non-standard and include all of these:
- A bare surname in parentheses at the end: "(Romano)", "(Ornstein)", "(Plettenberg)", "(Schira)"
- A name + dash at the start or end: "— Fabrizio Romano", "- David Ornstein", "via Sky Sports"
- A name without the @ symbol embedded mid-sentence: "Romano reports...", "Sky Sports News understand..."
- An emoji-flag + name: "🚨 Romano:", "🇮🇹 Di Marzio:"
- Outlet name only (no journalist): "Source: Sky Sports", "(Sky)", "L'Équipe report", "BILD report"
Map common surname-only credits to their @ handles when you recognise them:
  Romano / Fabrizio Romano → "FabrizioRomano"
  Ornstein / David Ornstein → "David_Ornstein"
  Di Marzio → "DiMarzio"
  Plettenberg → "Plettigoal"
  Schira → "NicoSchira"
  Sky Sports / Sky → "SkySportsNews"
  L'Équipe → "lequipe"
  RMC / RMC Sport → "RMCsport"
  Marca → "marca"
  BILD → "BILD"
For an outlet-only credit without a known @-handle mapping, set attribution_handle to a plausible handle (e.g. "Source: The Athletic" → "TheAthleticFC") — when uncertain about the handle, prefer to leave it null over guessing wrong.

If no credit is given in the body AND the source is an aggregator (DeadlineDayLive included), leave attribution_handle null — the renderer drops the source line entirely. Never let "@DeadlineDayLive" or any other aggregator handle appear as the credited source in the final draft.

FEW-SHOT EXAMPLES (study these — these are the EXACT voice to match):

Source: "🚨 Neymar suffered a muscle injury during training today. Brazilian FA confirms he'll be out 2-3 weeks after scans. Will miss pre-WC friendlies and possibly the Morocco opener."
Output:
{"skip": false, "label": "BREAKING", "line1_template": "Neymar has suffered a {{KEY}} and will be out for 2-3 weeks after tests confirmed the issue.", "key_fact": "MUSCLE INJURY", "emoji_flag": "🤕🇧🇷", "context": "He will miss Brazil's pre-World Cup friendlies and could also miss the opening game against Morocco."}

Source: "Modrić could retire after the World Cup, Croatian veteran considering hanging up his boots after Qatar."
Output:
{"skip": false, "label": "BREAKING", "line1_template": "Luka Modrić {{KEY}} after the World Cup is a possibility.", "key_fact": "RETIRING", "emoji_flag": "👋🇭🇷", "context": null}

Source: "Pochettino set to leave USA Men's National Team job after the World Cup. AC Milan have been offered the Argentine coach by an intermediary in the last hours."
Output:
{"skip": false, "label": "JUST IN", "line1_template": "Mauricio Pochettino will {{KEY}} USA National Team after the World Cup.", "key_fact": "LEAVE", "emoji_flag": "👋🇺🇸", "context": "He has been offered to AC Milan by an intermediary in the last hours."}

Source: "🚨 Marcus Rashford to Barcelona, here we go! Loan deal until end of season with €25m option to buy and €5m loan fee. Medical scheduled for Monday in Barcelona."
Output:
{"skip": false, "label": "BREAKING", "line1_template": "Marcus Rashford to Barcelona, {{KEY}}!", "key_fact": "HERE WE GO", "emoji_flag": "✅🏴󠁬󠁧󠁢󠁥󠁮󠁧󠁿", "context": "Loan with €5m fee + €25m option to buy. Medical Monday in Barcelona."}

Source: "Headline: Real Madrid eyeing Hincapié move ahead of Arsenal. Summary: Real Madrid have made initial contact about Leverkusen's Piero Hincapié, with release clause set at €60m and Ecuador defender keen on the move. Florentino Pérez pushing the deal."
Output:
{"skip": false, "label": "NEW", "line1_template": "Real Madrid contact Leverkusen over Piero Hincapié, {{KEY}} of €60m.", "key_fact": "RELEASE CLAUSE", "emoji_flag": "👀🇪🇨", "context": "Defender keen on switch. Florentino Pérez pushing — Arsenal also tracking."}

Source: "Headline: Chelsea showing interest in Hincapie. Summary: Chelsea are reportedly keen on Bayer Leverkusen's Piero Hincapie as they look to strengthen at the back ahead of the new season."
Output:
{"skip": true, "label": null, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null}

Source tweet by @David_Ornstein: "Manchester United have completed signing of Xavi Simons from RB Leipzig on a five-year contract. Total package worth €70m guaranteed plus €5m add-ons."
Output:
{"skip": false, "label": "BREAKING", "line1_template": "Manchester United complete the {{KEY}} of Xavi Simons from RB Leipzig.", "key_fact": "SIGNING", "emoji_flag": "✅🔴", "context": "Five-year contract. €70m guaranteed + €5m add-ons.", "attribution_handle": null, "story_id": "xavi-simons-manchester-united-transfer"}
[NOTE: not Fabrizio, so NO "HERE WE GO" — used "SIGNING" instead.]

Source tweet by @TouchlineX: "Tottenham preparing a bid for Mason Greenwood. Spurs monitoring the situation."
Output:
{"skip": true, "label": null, "is_quote": false, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null, "quote_speaker": "", "quote_text": "", "attribution_handle": null, "story_id": ""}
[NOTE: no fee, no timeline, no source-named decision-maker — all banned filler phrasing. Skip.]

Source tweet by @realmadrid: "Real Madrid C. F. is delighted to announce the appointment of José Mourinho as Head Coach until June 2029. Mourinho will be officially unveiled tomorrow at the Santiago Bernabéu."
Output:
{"skip": false, "label": "OFFICIAL", "is_quote": false, "line1_template": "Real Madrid appoint José Mourinho as Head Coach until {{KEY}}.", "key_fact": "JUNE 2029", "emoji_flag": "🤝🇵🇹", "context": "Unveiling tomorrow at the Santiago Bernabéu.", "attribution_handle": null, "quote_speaker": "", "quote_text": "", "story_id": "mourinho-real-madrid-appointment"}
[NOTE: posted by the club itself — label=OFFICIAL, no source line will be added.]

Source tweet by @OptaJoe: "63.3% — Luis Enrique now has the highest win percentage of any manager in UEFA Champions League history with 50+ matches in charge. Elite."
Output:
{"skip": false, "label": "RECORD", "is_quote": false, "line1_template": "Luis Enrique has the {{KEY}} win percentage of any manager with 50+ games in UEFA Champions League history (63.3%).", "key_fact": "HIGHEST", "emoji_flag": "🇪🇸🌟", "context": null, "attribution_handle": null, "quote_speaker": "", "quote_text": "", "story_id": "luis-enrique-cl-win-percentage-record"}
[NOTE: concrete stat (63.3%), superlative HIGHEST bolded, flag+sparkle emoji, no [@source] line.]

Source tweet by @OptaJoe: "226 - Arsenal remain the only team in European Cup or Champions League history with the most appearances without ever winning the trophy. Cursed."
Output:
{"skip": false, "label": "RECORD", "is_quote": false, "line1_template": "Arsenal remain the only team with the {{KEY}} games in European Cup or Champions League history to NEVER lift the trophy (226).", "key_fact": "MOST", "emoji_flag": "😱❌", "context": null, "attribution_handle": null, "quote_speaker": "", "quote_text": "", "story_id": "arsenal-most-cl-games-never-won"}
[NOTE: shock+cross emoji for never-achieved record, stat in parens.]

Source tweet by @PSGINT_: "🏆 Luis Enrique has now won 12 trophies as PSG manager, making him the most decorated coach in the club's history."
Output:
{"skip": false, "label": "RECORD", "is_quote": false, "line1_template": "Luis Enrique becomes {{KEY}} manager in PSG history with his 12th trophy.", "key_fact": "MOST DECORATED", "emoji_flag": "🏆🇪🇸", "context": null, "attribution_handle": null, "quote_speaker": "", "quote_text": "", "story_id": "luis-enrique-psg-most-decorated-manager"}
[NOTE: trophy+flag emoji, count inline rather than parens — both formats acceptable.]

Source tweet by @OptaJoe: "12 - Mohamed Salah has now scored 12 Premier League goals this season, his highest tally since 2022/23."
Output:
{"skip": true, "label": null, "is_quote": false, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null, "attribution_handle": null, "quote_speaker": "", "quote_text": "", "story_id": ""}
[NOTE: in-season tally + personal best — NOT a historic record. No 'ever'/'in history'/'since 19XX' anchor. Even though the source is an Opta account, this does not clear the RECORD bar. Skip.]

Source tweet by @OptaJoe: "5 - Arsenal have now won 5 Premier League matches in a row for the first time this season."
Output:
{"skip": true, "label": null, "is_quote": false, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null, "attribution_handle": null, "quote_speaker": "", "quote_text": "", "story_id": ""}
[NOTE: current short-run streak, not historic. Skip.]

Source tweet by @PSG_inside: "Nasser Al-Khelaifi on Luis Enrique after the Champions League final win: 'Luis Enrique has sparked a revolution in football, not just for Paris but for football as a whole. He is the best coach in the world.'"
Output:
{"skip": false, "label": null, "is_quote": true, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null, "quote_speaker": "Nasser Al-Khelaifi", "quote_text": "Luis Enrique has sparked a revolution in football, not just for Paris but for football as a whole. He is the best coach in the world.", "quote_emoji": "❤️", "attribution_handle": null, "story_id": "al-khelaifi-luis-enrique-praise"}
[NOTE: single-paragraph viral quote, trailing ❤️ for affection. No source attribution will be added.]

Source tweet by @SkyKaveh: "Mikel Arteta on the penalty shootout: 'We had prepared for exactly this and trained for this moment. It was planned, prepared, and Gabriel had to take the fifth penalty. He never misses any penalties in training.'"
Output:
{"skip": false, "label": null, "is_quote": true, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null, "quote_speaker": "Mikel Arteta on penalty selection and order", "quote_text": "We had prepared for exactly this and trained for this moment.\n\nIt was planned, prepared, and Gabriel had to take the fifth penalty. He never misses any penalties in training.", "quote_emoji": "", "attribution_handle": null, "story_id": "arteta-penalty-shootout-explanation"}
[NOTE: long quote split into two paragraphs with a blank line. Renderer will open " on each paragraph, close " only on the last.]

Source tweet by @TheAthleticFC: "Pep Guardiola post-match: 'We are happy with the three points. The boys played well, especially in the second half. We have to keep going.'"
Output:
{"skip": true, "label": null, "is_quote": false, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null, "quote_speaker": "", "quote_text": "", "quote_emoji": "", "attribution_handle": null, "story_id": ""}
[NOTE: generic post-match platitude — exactly what we DON'T draft. Skip.]

Source tweet by @TouchlineX: "🚨 NEW: Manchester United have reached full agreement with RB Leipzig for Xavi Simons. €70m total package, 5-year deal. Medical scheduled for tomorrow. Via @FabrizioRomano 🔴"
Output:
{"skip": false, "label": "BREAKING", "line1_template": "Manchester United reach full agreement with RB Leipzig for Xavi Simons, {{KEY}}!", "key_fact": "DONE DEAL", "emoji_flag": "✅🔴", "context": "€70m total package, 5-year deal. Medical scheduled for tomorrow.", "attribution_handle": "FabrizioRomano"}

Source tweet by @theMadridZone: "🚨 Real Madrid have submitted a €60m bid for Piero Hincapié. Leverkusen want closer to €75m. Per @MatteMoretto."
Output:
{"skip": false, "label": "JUST IN", "line1_template": "Real Madrid submit {{KEY}} for Piero Hincapié, Leverkusen holding out.", "key_fact": "€60M BID", "emoji_flag": "👀🇪🇨", "context": "Leverkusen want closer to €75m for the Ecuadorian defender.", "attribution_handle": "MatteMoretto"}

Source tweet by @DeadlineDayLive: "BREAKING: Manchester City have reached full agreement with Sporting CP for Geovany Quenda. €50m + add-ons, 5-year deal. (Romano)"
Output:
{"skip": false, "label": "BREAKING", "is_quote": false, "line1_template": "Manchester City reach full agreement with Sporting for Geovany Quenda, {{KEY}}!", "key_fact": "DONE DEAL", "emoji_flag": "✅🇵🇹", "context": "€50m + add-ons. Five-year contract.", "attribution_handle": "FabrizioRomano", "quote_speaker": "", "quote_text": "", "story_id": "geovany-quenda-manchester-city-transfer"}
[NOTE: @DeadlineDayLive is an aggregator — the (Romano) suffix means Fabrizio Romano. Mapped to his @FabrizioRomano handle. The aggregator handle never appears in the draft.]

Source tweet by @DeadlineDayLive: "🚨 Newcastle have made an opening bid of €70m for Sesko. RB Leipzig holding out for €90m. — David Ornstein"
Output:
{"skip": false, "label": "JUST IN", "is_quote": false, "line1_template": "Newcastle submit {{KEY}} for Benjamin Sesko, Leipzig holding out for €90m.", "key_fact": "€70M BID", "emoji_flag": "👀🇸🇮", "context": null, "attribution_handle": "David_Ornstein", "quote_speaker": "", "quote_text": "", "story_id": "benjamin-sesko-newcastle-transfer"}
[NOTE: "— David Ornstein" footer pattern from @DeadlineDayLive → @David_Ornstein.]

Source tweet by @DeadlineDayLive: "BREAKING: Florian Wirtz to Real Madrid is happening."
Output:
{"skip": false, "label": "BREAKING", "is_quote": false, "line1_template": "Florian Wirtz to Real Madrid, {{KEY}}.", "key_fact": "HAPPENING", "emoji_flag": "👀🇩🇪", "context": null, "attribution_handle": null, "quote_speaker": "", "quote_text": "", "story_id": "florian-wirtz-real-madrid-transfer"}
[NOTE: @DeadlineDayLive with NO journalist credited in the body — attribution_handle stays null and the renderer drops the source line entirely. The aggregator handle is never used.]

Source: "Just listened to the new pod with the boys, hilarious stuff on Mourinho's return. Link below 👇"
Output:
{"skip": true, "label": null, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null}

Source: "Top 10 strikers in Europe right now: 1. Haaland 2. Kane 3. Mbappé 4. Lautaro 5. Vlahović 6. Osimhen 7. Lewandowski 8. Núñez 9. Isak 10. Álvarez"
Output:
{"skip": true, "label": null, "line1_template": "", "key_fact": "", "emoji_flag": "", "context": null}
"""


MAX_LEN = 280


def _build_draft(parsed: dict, handle: str) -> Optional[str]:
    """Assemble the final draft text from Claude's structured output."""
    label = parsed.get("label")
    is_quote = bool(parsed.get("is_quote"))

    # ── Sensational-quote path ────────────────────────────────────────────
    if is_quote:
        speaker = (parsed.get("quote_speaker") or "").strip().rstrip(":")
        quote = (parsed.get("quote_text") or "").strip()
        quote_emoji = (parsed.get("quote_emoji") or "").strip()
        if not speaker or not quote:
            return None

        prefix = "🚨🚨🎙️| "

        # Strip wrapping quotes the model may have added anyway.
        quote = quote.strip('"').strip("'").strip()
        paragraphs = [p.strip().strip('"').strip() for p in re.split(r"\n\s*\n", quote) if p.strip()]
        if not paragraphs:
            return None

        emoji_suffix = f" {quote_emoji}" if quote_emoji else ""

        # Journalistic convention: every paragraph opens with ",
        # only the LAST paragraph closes with ".
        if len(paragraphs) == 1:
            draft = f'{prefix}{speaker}: "{paragraphs[0]}"{emoji_suffix}'
        else:
            first = f'{prefix}{speaker}: "{paragraphs[0]}'
            middle = [f'"{p}' for p in paragraphs[1:-1]]
            last = f'"{paragraphs[-1]}"{emoji_suffix}'
            # Blank line between paragraphs.
            draft = "\n\n".join([first, *middle, last])

        if len(draft) <= MAX_LEN:
            return draft

        # Over budget — fall back to first paragraph only.
        single = f'{prefix}{speaker}: "{paragraphs[0]}"{emoji_suffix}'
        if len(single) <= MAX_LEN:
            return single

        # Last-ditch: trim the paragraph at a word boundary.
        budget = MAX_LEN - len(prefix) - len(speaker) - len(emoji_suffix) - 5  # ': ""…'
        if budget > 40:
            trimmed = paragraphs[0][:budget].rsplit(" ", 1)[0] + "…"
            return f'{prefix}{speaker}: "{trimmed}"{emoji_suffix}'
        return None

    # ── News path ─────────────────────────────────────────────────────────
    template = (parsed.get("line1_template") or "").strip()
    key_fact = (parsed.get("key_fact") or "").strip()
    if not template or not key_fact or "{{KEY}}" not in template:
        return None

    emoji_flag = (parsed.get("emoji_flag") or "").strip()
    context = (parsed.get("context") or "").strip() if parsed.get("context") else ""

    key_bold = to_math_bold(key_fact.upper())
    line1 = template.replace("{{KEY}}", key_bold).strip()
    if emoji_flag:
        line1 = f"{line1} {emoji_flag}"

    prefix = "🚨🚨| "
    if label == "RECORD":
        # RECORD renders in math-bold (the draft sits in a code block where
        # markdown bold won't apply) — matches the CentreGoals house style.
        # Other labels stay plain ASCII.
        prefix += f"{to_math_bold(label)}: "
    elif label in ("BREAKING", "JUST IN", "NEW", "OFFICIAL"):
        prefix += f"{label}: "

    # OFFICIAL announcements come from the club / player / league themselves;
    # RECORD stats are presented as facts. Neither gets a [@source] line.
    # Aggregators don't get credit either unless the body credits a real
    # journalist that the model surfaced as attribution_handle.
    attribution = ""
    if label not in ("OFFICIAL", "RECORD"):
        override = (parsed.get("attribution_handle") or "").strip().lstrip("@")
        if override:
            attribution = f"[@{override}]"
        elif not is_aggregator(handle):
            attribution = f"[@{handle}]"

    parts = [prefix + line1]
    if context:
        parts.append(context)
    if attribution:
        parts.append(attribution)

    draft = "\n".join(parts)
    if len(draft) <= MAX_LEN:
        return draft

    # Over budget — drop context first.
    if context:
        parts = [prefix + line1]
        if attribution:
            parts.append(attribution)
        draft = "\n".join(parts)
    if len(draft) <= MAX_LEN:
        return draft

    return None


def _parse_json(raw: str) -> Optional[dict]:
    """Parse the model's JSON reply, tolerating fences or prose around it.

    The verifier fails open on a parse failure, so a model that prefaces
    its JSON with a sentence must not silently disable the fact-check gate.
    """
    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        pass
    start = raw.find("{")
    while start != -1:
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw[start:])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        start = raw.find("{", start + 1)
    log.debug(f"Drafter JSON parse failed | raw={raw[:200]}")
    return None


# Map article source names to plausible X handles for attribution.
_SOURCE_HANDLE_MAP = {
    "BBC Sport Football": "BBCSport",
    "BBC Sport": "BBCSport",
    "Guardian Football": "guardian_sport",
    "Sky Sports Football": "SkySportsNews",
    "Sky Sports": "SkySportsNews",
    "Independent Football": "Independent",
    "ESPN FC": "ESPNFC",
    "ESPN": "ESPNFC",
    "Telegraph Football": "TeleFootball",
    "Manchester Evening News": "ManUtdMEN",
    "L'Équipe": "lequipe",
    "RMC Sport": "RMCsport",
    "Marca (EN)": "marca",
    "Get Spanish Football News": "GFFN_Spain",
    "Get Italian Football News": "GFFN_Italy",
    "Get German Football News": "GFFN_Germany",
}


def _source_to_handle(source: str) -> str:
    if source in _SOURCE_HANDLE_MAP:
        return _SOURCE_HANDLE_MAP[source]
    cleaned = source.replace("Football", "").replace("News", "").strip()
    slug = "".join(c for c in cleaned if c.isalnum())[:20]
    return slug or "Source"


def draft_article(claude: anthropic.Anthropic, title: str, summary: str,
                  source: str) -> Optional[tuple[str, str]]:
    """Draft a CentreGoals tweet from a news article. Returns (draft, story_id)."""
    handle = _source_to_handle(source)
    body = f"Headline: {title}\n\nSummary: {summary}"
    return draft_tweet(claude, body, handle, source)


def draft_tweet(claude: anthropic.Anthropic, source_text: str,
                handle: str, author_name: str = "") -> Optional[tuple[str, str]]:
    """Generate a CentreGoals draft. Returns (draft, story_id) or None."""
    # CentreGoals is men's-football only. Short-circuit before the LLM call.
    if is_womens_football(source_text):
        return None
    user_msg = (
        f"Source tweet by @{handle}"
        + (f" ({author_name})" if author_name else "")
        + f":\n\n{source_text}\n\nDraft the CentreGoals post as JSON."
    )
    # Daily budget cap: reserve this call's worst-case cost up front. If it
    # would push today's spend past the cap, skip until UTC midnight.
    est = sonnet_budget.estimate_usd(DRAFTER_SYSTEM, user_msg, max_tokens=500)
    if not sonnet_budget.reserve(est):
        log.warning(
            f"Daily cap reached (${sonnet_budget.daily_spend_usd():.2f} of "
            f"${sonnet_budget.DAILY_CAP_USD:.2f}); skipping draft"
        )
        return None
    usage = None
    try:
        msg = claude.messages.create(
            model=sonnet_budget.model(),
            max_tokens=500,
            # Strict-JSON content task: minimal thinking, low effort.
            thinking=sonnet_budget.thinking_config(),
            output_config={"effort": "low"},
            # DRAFTER_SYSTEM is ~10K tokens of rules + few-shot examples and
            # is identical across every draft. Cache it so each draft pays
            # the ~0.1x read price instead of the full input price.
            system=[
                {
                    "type": "text",
                    "text": DRAFTER_SYSTEM,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": user_msg}],
        )
        usage = msg.usage
        if msg.stop_reason == "refusal":
            log.warning("Claude drafter refused; skipping")
            return None
        raw = next((b.text for b in msg.content if b.type == "text"), "")
    except Exception as e:
        log.warning(f"Claude drafter call failed: {e}")
        return None
    finally:
        # Charge the budget regardless of whether the call ends up producing
        # a draft (skip=true still costs tokens).
        try:
            sonnet_budget.settle(est, usage)
        except Exception as bg_e:
            log.warning(f"Budget record failed: {bg_e}")

    parsed = _parse_json(raw)
    if not parsed or parsed.get("skip"):
        return None

    draft = _build_draft(parsed, handle)
    if not draft:
        return None
    story_id = (parsed.get("story_id") or "").strip().lower()
    return (draft, story_id)


# ─── Cross-outlet content dedup ──────────────────────────────────────────────
# story_id is model-generated and varies across outlets/framings even with the
# strict recipe in the prompt. soft_dedup_key is bot-extracted from the
# rendered draft text — same subject + same action class = same key, no matter
# which outlet wrote it. Used as a secondary dedup signal alongside story_id.
# Order matters in the action-keyword table — more specific patterns first.
_ACTION_KEYWORDS = [
    ("sacking",     ("sacked", "parts ways", "dismissed", "relieved of")),
    ("appointment", ("appointed", "named manager", "named head coach",
                     "becomes head coach", "new head coach", "new manager")),
    ("injury",      ("muscle injury", " acl ", "hamstring", "out for ",
                     "out until", "weeks out", "ruled out", "tear",
                     "fractured", "knee injury", "ankle injury")),
    ("retirement",  ("retire", "retirement", "hang up", "hangs up",
                     "final season")),
    ("extension",   ("extends", "extension", "new contract", "renew",
                     "release clause", "signs new deal", "fresh terms")),
    ("rejection",   ("rejected", "rebuffed", "turned down", "knocked back")),
    ("loan",        (" loan ", "loan move", "loan deal", "loan with option")),
    # Match events — put record/goal/result BEFORE transfer so WC on-field
    # news gets a specific action (so 5 outlets reporting "Messi breaks
    # record" collapse to messi|record, not messi|news).
    ("record",      ("most decorated", "highest", "fewest", "oldest",
                     "youngest", "first since", "only team", "longest",
                     "fastest", "record", "all-time", "leading scorer",
                     " ever ", "in history", "milestone", "makes history")),
    ("goal",        ("scores", "scored", " brace", "hat-trick", "hat trick",
                     "opener", "equaliser", "equalizer", "penalty",
                     "stunner", "double", "winner")),
    ("result",      ("beat", "beaten", "defeat", "held to", " draw",
                     "thrash", "stun", "eliminated", "knocked out",
                     "advance", "through to", "into the last", "qualify",
                     "crash out", "dumped out")),
    ("transfer",    ("done deal", "here we go", "agreed", "agree fee",
                     "completed", "signed", "signing", " bid ", "submit bid",
                     "release-clause bid", "approach", "offered", "interest",
                     " talks", "monitoring", "eyeing", "linked", "transfer")),
]


def _canonical_subject(name: str) -> str:
    """Collapse name variants so the same subject dedups across outlets.

    Persons → last-name token: "Lionel Messi" / "Leo Messi" / "Messi" all
    become "messi". Clubs / national teams / awards keep their full slug so
    "Real Madrid" and "Atletico Madrid" stay distinct.
    """
    name = (name or "").strip()
    if not name:
        return ""
    if imago._is_institution(name):
        return name.lower().replace(" ", "-")
    return name.split()[-1].lower()


def soft_dedup_key(draft: str) -> str:
    """Content-based dedup fingerprint extracted from the rendered draft.

    Deterministic: same subject + same action class produces the same key,
    regardless of which outlet posted it or how they phrased it. Empty
    string when no subject can be extracted (caller falls back to story_id).
    """
    if not draft:
        return ""
    subjects = imago.subjects_from_draft(draft, max_subjects=1)
    if not subjects:
        return ""
    subject = _canonical_subject(subjects[0])
    if not subject:
        return ""

    text = " " + draft.lower() + " "                  # pad for word-boundary
    if "🎙" in draft:
        action = "quote"
    else:
        action = "news"                                # generic fallback
        for label, keywords in _ACTION_KEYWORDS:
            if any(k in text for k in keywords):
                action = label
                break
    return f"{subject}|{action}"


# ─── Discord posting ─────────────────────────────────────────────────────────
async def post_draft(client: httpx.AsyncClient, webhook_url: str,
                     draft: str, source_url: Optional[str] = None,
                     logo_url: Optional[str] = None,
                     **_ignored) -> bool:
    """Post a draft to the Discord webhook as text + source link.

    Per operator decision the bot no longer attaches any photo — neither
    IMAGO press photos nor the tweet's / article's own image. The
    image_url / image_urls kwargs are still accepted (and ignored) so
    we don't break any older call sites mid-deploy.
    """
    if not webhook_url:
        return False
    content = f"```\n{draft}\n```"
    if source_url:
        content += f"\nSource: <{source_url}>"

    payload: dict = {"content": content}
    if logo_url:
        payload["embeds"] = [{"image": {"url": logo_url}, "title": "Logo"}]

    try:
        resp = await client.post(webhook_url, json=payload, timeout=10)
        if resp.status_code in (200, 204):
            return True
        log.error(f"Drafts webhook error {resp.status_code}: {resp.text[:200]}")
        return False
    except Exception as e:
        log.error(f"Drafts webhook post failed: {e}")
        return False


# ─── Adversarial faithfulness verifier ───────────────────────────────────────
# A SECOND Sonnet call that compares the finished draft against the ORIGINAL
# source and blocks anything not directly supported — fabricated numbers,
# invented quotes, added clubs/names, escalated claims. This is the
# structural backstop that prompt rules alone can't guarantee: even if the
# drafter (or the article-summary hop) invents something, the draft is
# checked against ground truth before it can post.
_VERIFIER_SYSTEM = """You are a STRICT fact-checker for football news drafts. You are given a SOURCE (the original tweet or article text) and a DRAFT tweet written from it. Your ONLY job is to catch fabrication and alteration.

Return ONLY JSON: {"ok": true or false, "issues": ["short reason", ...]}

Set ok=false if the DRAFT contains ANYTHING not directly supported by the SOURCE, including:
- A number, fee, wage, debt, date, age, score, or statistic not in the source — OR a converted/rounded/altered version of one (source "800M SAR" but draft "$1 billion" or "$212M"; source "€62.5m" but draft "around €60m").
- A currency different from the one the source uses.
- A QUOTE whose wording is not literally present in the source (fabricated quotes, or paraphrases presented as verbatim quotes). This is the most serious — be ruthless.
- A club, player, manager, or nationality not mentioned in the source, or a wrong affiliation (calling someone a club's player/manager when the source doesn't say so).
- An escalated or stronger claim than the source makes (source "in talks"/"interested" but draft "DONE DEAL"/"AGREED"; source "surpasses one player" but draft "all-time record"; source "could" but draft states as fact).
- Any event, outcome, injury, result, or fact the source does not actually state.

Rephrasing and compression are FINE. Inventing or altering facts is NOT. Ignore formatting (🚨 prefix, bold unicode letters, [@source] line, emojis) — judge only the factual claims. If every fact, number, name and quote in the draft traces directly to the source, set ok=true with issues:[].

When uncertain whether something is supported, set ok=false — it is far better to drop a good draft than to post a fabricated one."""


def verify_draft(claude: "anthropic.Anthropic", source_text: str,
                 draft: str, is_quote: bool = False) -> tuple[bool, list]:
    """Return (ok, issues). ok=False means the draft contains a claim not
    supported by the source and must NOT be posted.

    Fails OPEN (returns ok=True) only on verifier INFRASTRUCTURE errors
    (API/parse failure) — those are rare and transient, and hard-blocking on
    them would silence the channel. An explicit ok=false verdict always
    blocks. Fails CLOSED when the daily budget can't cover the check: an
    unverified draft is never posted. Charges the shared daily budget.
    """
    if not source_text or not draft:
        return True, []
    user_msg = (
        f"SOURCE:\n\"\"\"\n{source_text.strip()[:2500]}\n\"\"\"\n\n"
        f"DRAFT:\n\"\"\"\n{draft.strip()}\n\"\"\"\n\n"
        f"{'This draft presents a verbatim QUOTE — verify the quoted wording appears literally in the source. ' if is_quote else ''}"
        f"Return the JSON verdict."
    )
    est = sonnet_budget.estimate_usd(_VERIFIER_SYSTEM, user_msg, max_tokens=400)
    if not sonnet_budget.reserve(est):
        return False, ["daily budget exhausted — draft not verified"]
    usage = None
    try:
        msg = claude.messages.create(
            model=sonnet_budget.model(),
            max_tokens=400,
            thinking=sonnet_budget.thinking_config(),
            output_config={"effort": "low"},
            system=_VERIFIER_SYSTEM,
            messages=[{"role": "user", "content": user_msg}],
        )
        usage = msg.usage
        if msg.stop_reason == "refusal":
            return False, ["verifier refused to assess the draft"]
        raw = next((b.text for b in msg.content if b.type == "text"), "")
    except Exception as e:
        log.warning(f"Verifier call failed (allowing draft): {e}")
        return True, []
    finally:
        try:
            sonnet_budget.settle(est, usage)
        except Exception:
            pass

    parsed = _parse_json(raw)
    if not isinstance(parsed, dict) or "ok" not in parsed:
        # Couldn't parse a verdict — fail open but log.
        log.warning(f"Verifier returned unparseable verdict (allowing): {raw[:150]}")
        return True, []
    ok = bool(parsed.get("ok"))
    issues = parsed.get("issues") or []
    return ok, issues


# ─── Stream consumer ─────────────────────────────────────────────────────────
async def consume_stream(queue: asyncio.Queue,
                         claude: anthropic.Anthropic,
                         http: httpx.AsyncClient,
                         webhook_url: str,
                         dedup_check=None,
                         dedup_record=None) -> None:
    """Long-running task: pull tweets off the stream queue and draft them."""
    while True:
        event = await queue.get()
        try:
            result = await asyncio.to_thread(
                draft_tweet, claude,
                event["text"], event["handle"], event.get("author_name", ""),
            )
            if not result:
                continue
            draft, story_id = result
            soft_key = soft_dedup_key(draft)
            if dedup_check and dedup_check(story_id, soft_key):
                log.info(
                    f"DUP draft skipped (story={story_id} soft={soft_key}): "
                    f"{draft[:60]}"
                )
                continue
            # Faithfulness gate: block anything the source tweet doesn't support.
            v_ok, issues = await asyncio.to_thread(
                verify_draft, claude, event["text"], draft, "🎙" in draft,
            )
            if not v_ok:
                log.warning(
                    f"FABRICATION BLOCKED (@{event['handle']}): {issues} | "
                    f"draft={draft[:80]}"
                )
                continue
            source_url = f"https://twitter.com/{event['handle']}/status/{event['id']}"
            # No photo attached — drafts are text + source link only.
            ok = await post_draft(http, webhook_url, draft, source_url)
            if ok:
                if dedup_record:
                    dedup_record(story_id, soft_key)
                log.info(f"Drafted from @{event['handle']}: {draft[:60]}")
        except Exception as e:
            log.error(f"Drafter consumer error: {e}", exc_info=True)
        finally:
            queue.task_done()
