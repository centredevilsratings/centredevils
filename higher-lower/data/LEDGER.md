# Data ledger

Checked on 30 December 2026. This file records where every row in `transfers.json` came from, what was left out, and what could not be verified.

## Read this first

- **The source is Sky Sports, not Transfermarkt.** Transfermarkt refused access from this build environment, so no row comes from it. Wikipedia and the BBC were also unreachable. You asked for the fees to be procured another way; Sky Sports was the one outlet that could be read consistently.
- **The pages were not opened directly.** The figures were read from search-result summaries of Sky Sports pages, with the search restricted to skysports.com. A summary can misquote a page. Each row's `sourceUrl` is the Sky Sports page the summary cited; those links have not been opened to confirm they load.
- **Spot-check before launch.** Open a sample of `sourceUrl` links and compare the fee. Anything wrong is a one-line fix in `transfers.json`.

## What is in the file

- 181 rows, all in GBP millions, as Sky Sports reported them. Sky converts euro deals to pounds itself; nothing was converted here.
- `sourceUrl` is a Sky Sports article or window list, not a Transfermarkt page.
- `verifiedOn` is the day the figure was read (2026-12-30).
- `clubs` holds the selling and buying club. The club packs filter on it.
- `window` is `winter` for January deals. The January pack filters on it.

## How a fee was chosen

Recorded:

- The fee Sky Sports gives for the completed deal, taken from its window "ins and outs" list or its report of the signing.
- Where Sky splits a fee into a guaranteed sum plus add-ons and gives the total, the total.

Left out and listed below:

- Undisclosed fees.
- "Plus add-ons" with no total.
- Ranges, and "up to" or "could rise to" ceilings with no single figure for the completed deal.
- Two different Sky figures more than 10% apart.
- Entries where Sky's list does not make the direction of the move clear.
- Players who are retired or whose playing status is in doubt.

## Rows recorded with a note

Totals that include add-ons (guaranteed sum + add-ons, as Sky reports them):

- Mateo Kovačić 2023: £25m + £5m.
- Moisés Caicedo 2023: £100m + £15m.
- Aaron Wan-Bissaka 2019: £45m + £5m.
- Rayan Aït-Nouri 2025: £31m + £5.3m. One Sky list rounds it to £36m.
- Viktor Gyökeres 2025: £55m + £8.5m.
- Takumi Minamino 2022: £12.9m + £2.6m.
- Omar Marmoush 2025: £59m + £4.2m.
- Benjamin Šeško 2025: £66.26m + £7.36m.
- Savinho 2026: £75m + £10m.
- Adam Wharton 2024: £18m rising to £22m. Sky's list shows £22m.
- Bryan Mbeumo 2025: Sky's report of the completed deal says £71m, described elsewhere as "up to" £71m.

Small differences between Sky pieces (under 10%; the first figure is the one recorded):

- Vitor Reis £29.6m, also £29.4m.
- Patrick Dorgu £29.6m, also £30m.
- Antoine Semenyo £64m; his release clause was described as £65m.
- Brennan Johnson 2026 £35m, also £34m.
- Fabinho 2018 £43.7m, also £43m.
- Rodri 2019 £62.5m, also £62.8m and £68.2m.
- Martín Zubimendi £51m, also £50.5m.
- Florian Wirtz £116m, also £116.5m.

Other notes:

- Erling Haaland 2022: £51.1m is the release clause. Sky puts the full cost with agents' fees and other costs at £85.5m.
- Rasmus Højlund 2026: Sky lists £38m to Napoli. The move began as a loan with a conditional obligation to buy.
- Donny van de Beek and Alex Telles: the Sky piece gives the fees without the window. Summer 2020 was assigned from their signing dates.
- Philippe Coutinho 2018: Sky says "understood to be" £146m.
- Mohamed Salah 2017: £39.5m, as quoted in a Sky article from that summer.
- Liam Delap and Taylor Harwood-Bellis 2024: Sky lists both at £20m.
- January 2026 and summer 2026: Sky's lists for these windows had some entries under the wrong heading. Rows where the direction was unclear were left out.

## Left out until you approve (39 rows)

To approve one, add it to `transfers.json` with the fee you accept, then run `npm test`.

| Player | From | To | Window | What Sky Sports shows | Why it is left out |
|---|---|---|---|---|---|
| Scott McTominay | Manchester United | Napoli | summer 2024 | £21m plus add-ons | add-ons not totalled |
| Fábio Carvalho | Fulham | Liverpool | summer 2022 | undisclosed | undisclosed |
| Giovanni Leoni | Parma | Liverpool | summer 2025 | £26m plus add-ons | add-ons not totalled |
| Riyad Mahrez | Manchester City | Al-Ahli | summer 2023 | "up to £30m" | a ceiling, not a fee |
| Julián Álvarez | Manchester City | Atlético Madrid | summer 2024 | "up to £82m", £64m up front | a ceiling, not a fee |
| João Cancelo | Manchester City | Al-Hilal | summer 2024 | undisclosed | undisclosed |
| James Trafford | Burnley | Manchester City | summer 2025 | £27m paid, deal "worth £31m" | two figures for one deal |
| Alexis Mac Allister | Brighton & Hove Albion | Liverpool | summer 2023 | "around £35m", could rise to £55m | estimate with a wide range |
| Wataru Endo | Stuttgart | Liverpool | summer 2023 | bid "around £16m" | no completed-deal figure found |
| Jordan Henderson | Liverpool | Al-Ettifaq | summer 2023 | £12m in one Sky report, "around £13m" in another | estimate |
| Fred | Manchester United | Fenerbahçe | summer 2023 | £8.6m plus £4.3m add-ons | add-ons not totalled |
| Anthony Elanga | Manchester United | Nottingham Forest | summer 2023 | undisclosed | undisclosed |
| Kalvin Phillips | Leeds United | Manchester City | summer 2022 | £50m in the search digest; other reports at the time said £45m | needs a second look |
| Mason Mount | Chelsea | Manchester United | summer 2023 | £60m listed, no completed-deal article found | needs a second look |
| Mykhailo Mudryk | Shakhtar Donetsk | Chelsea | January 2023 | £88.5m | fee is clear, but his playing status is in doubt (doping case), so "active" is not confirmed |
| Cody Gakpo | PSV Eindhoven | Liverpool | January 2023 | "between £35m and £45m"; £45m in a later Sky piece | a range |
| Dele Alli | Tottenham Hotspur | Everton | January 2022 | £40m listed, widely understood as a ceiling | a ceiling, and he has been without a club |
| Abdukodir Khusanov | Lens | Manchester City | January 2025 | £33.5m plus bonuses | bonuses not totalled |
| Morgan Rogers | Middlesbrough | Aston Villa | January 2024 | initial £8m, could rise to £15m | a range |
| Rayan | Vasco da Gama | Bournemouth | January 2026 | £30.3m, but Sky's list shows the direction inconsistently | direction unclear in the source |
| Alex Tóth | Ferencváros | Bournemouth | January 2026 | £13m, but Sky's list shows the direction inconsistently | direction unclear in the source |
| Bradley Barcola | Paris Saint-Germain | Liverpool | summer 2026 | £123m, found in one Sky tracker page only | single weak listing |
| Lucca Brughmans | Genk | Liverpool | summer 2026 | £30m, but also listed as an outgoing loan | entry conflicts within Sky's list |
| Curtis Jones | Liverpool | Inter Milan | summer 2026 | £30m, direction unclear in Sky's list | direction unclear in the source |
| Stefan Bajcetic | Liverpool | Celta Vigo | summer 2026 | undisclosed | undisclosed |
| Ollie Watkins | Aston Villa | Al-Hilal | summer 2026 | £50m, but listed under Villa's "In" heading and a later Sky piece has him still at Villa | entry looks wrong in the source |
| Douglas Luiz | Aston Villa | Juventus | summer 2024 | £21m in Sky's list; the deal included players moving the other way | part-exchange, cash figure is not the fee |
| Richarlison | Everton | Tottenham Hotspur | summer 2022 | £60m in Sky's done-deals log, £50m in Sky's spending round-up | two Sky figures more than 10% apart |
| Daniel James | Swansea City | Manchester United | summer 2019 | £15m in one Sky piece, £18m in another | two Sky figures more than 10% apart |
| Bruno Fernandes | Sporting CP | Manchester United | January 2020 | initial £46.6m; £67.7m in a later Sky piece | initial fee and ceiling far apart |
| Naby Keïta | RB Leipzig | Liverpool | summer 2018 | £48m release clause "plus an undisclosed premium"; later about £52.75m | part of the fee undisclosed |
| Raphaël Varane | Real Madrid | Manchester United | summer 2021 | £41m | retired player, belongs in the Legends pack |
| Thiago Alcântara | Bayern Munich | Liverpool | summer 2020 | £20m | retired player, belongs in the Legends pack |
| Takumi Minamino | Red Bull Salzburg | Liverpool | January 2020 | no fee in the Sky pieces found | no figure found |
| Romain Esse | Millwall | Crystal Palace | January 2025 | undisclosed | undisclosed |
| Andrés García | Levante | Aston Villa | January 2025 | undisclosed | undisclosed |
| Casemiro | Real Madrid | Manchester United | summer 2022 | £59.5m in Sky's window list, £70m in another Sky piece | two Sky figures more than 10% apart |
| Manuel Akanji | Borussia Dortmund | Manchester City | summer 2022 | £15m in Sky's signing report, "in the region of £17m" in another Sky piece | two Sky figures more than 10% apart |
| Kieran Trippier | Atlético Madrid | Newcastle United | January 2022 | £12m in one Sky list, £15m in Sky's spending breakdown | two Sky figures more than 10% apart |

## Could not verify

- **Fees against Transfermarkt.** Not possible from here. Sky Sports figures often differ from Transfermarkt's by a few million, mostly because of add-ons and exchange rates.
- **Name spellings.** Sky Sports drops accents. Names are spelled with their usual accents from general knowledge, not checked against Transfermarkt.
- **Active status.** Not checked against Transfermarkt. Players were screened from general knowledge, which is reliable to mid-2026. Left out on that basis: Raphaël Varane and Thiago Alcântara (retired), Dele Alli and Mykhailo Mudryk (status in doubt). Worth a second look because of age or a recent move: Cristiano Ronaldo, Kyle Walker, Matteo Darmian, Danilo, Jorginho, Philippe Coutinho and Mohamed Salah.
- **Summer 2026 rows.** These rest on Sky's window list alone. Treat them as the least certain rows in the file.
- **Source links.** Not opened, as noted above.

## Source pages

| Rows | Sky Sports page |
|---|---|
| 29 | https://www.skysports.com/football/news/11743/13363157/transfer-news-summer-transfer-window-2025-premier-league-ins-outs-and-confirmed-deals |
| 26 | https://www.skysports.com/football/news/13546618/transfer-news-summer-transfer-window-2026-premier-league-deals-ins-and-outs |
| 18 | https://www.skysports.com/football/news/13137622/transfer-news-summer-transfer-window-2024-premier-league-ins-and-outs |
| 14 | https://www.skysports.com/transfer/news/11095/12625224/transfer-news-summer-transfer-window-2022-premier-league-ins-and-outs |
| 10 | https://www.skysports.com/transfer/news/13488645/transfer-news-january-transfer-window-2026-premier-league-deals-ins-and-outs |
| 7 | https://www.skysports.com/football/news/11095/12482997/transfer-news-january-transfer-window-2022-premier-league-ins-and-outs |
| 7 | https://www.skysports.com/football/news/11661/12942142/premier-league-transfers-chelsea-man-city-arsenal-man-utd-tottenham-liverpool-and-newcastle-top-spending-chart |
| 7 | https://www.skysports.com/football/news/13280582/transfer-news-january-transfer-window-2025-premier-league-deals-ins-and-outs |
| 5 | https://www.skysports.com/football/news/12625254/transfer-news-summer-transfer-window-done-deals-june-2022 |
| 4 | https://www.skysports.com/football/news/12775591/transfer-news-january-transfer-window-2023-premier-league-ins-and-outs |
| 3 | https://www.skysports.com/football/news/11661/11780339/how-much-did-premier-league-clubs-spend-on-transfers-in-summer-window |
| 3 | https://www.skysports.com/football/news/13025536/premier-league-done-deals-club-by-club |
| 2 | https://www.skysports.com/football/news/11661/12513255/manchester-united-transfer-hits-and-misses-under-ed-woodward |
| 2 | https://www.skysports.com/football/news/12354237/manchester-united-transfer-news-summer-transfer-window-2021 |
| 2 | https://www.skysports.com/football/news/12952052/frantic-end-to-a-summer-window-that-transformed-the-transfer-market |
| 2 | https://www.skysports.com/football/news/13279921/premier-league-transfers-man-city-brighton-and-man-utd-biggest-spenders |
| 2 | https://www.skysports.com/football/news/12691/13422919/arsenal-transfer-news-gunners-hectic-deadline-day-completes-record-breaking-summer |
| 1 | https://www.skysports.com/football/news/11669/11010426/liverpool-confirm-club-record-lb48m-naby-keita-will-join-next-summer |
| 1 | https://www.skysports.com/transfer/news/12691/11200027/philippe-coutinho-seals-146m-barcelona-move-from-liverpool |
| 1 | https://www.skysports.com/football/news/11669/11186626/liverpool-agree-deal-to-sign-virgil-van-dijk-from-southampton-for-75m |
| 1 | https://www.skysports.com/football/news/11661/11449358/jurgen-klopp-v-jose-mourinho-transfer-spending-compared |
| 1 | https://www.skysports.com/football/news/11669/11445018/jurgen-klopp-defends-liverpool-spending-following-alisson-signing |
| 1 | https://www.skysports.com/football/news/11777955/how-did-each-premier-league-club-fare-this-transfer-window-our-reporters-inside-track |
| 1 | https://www.skysports.com/football/news/11679/11864064/manchester-city-and-the-january-transfer-window |
| 1 | https://www.skysports.com/football/news/11095/11756057/man-city-pay-rodri-release-clause-so-he-can-leave-atletico-madrid |
| 1 | https://www.skysports.com/football/news/11667/11749756/manchester-united-sign-aaron-wan-bissaka-on-five-year-deal-from-crystal-palace |
| 1 | https://www.skysports.com/football/news/12046303/liverpool-sign-kostas-tsimikas-from-olympiakos-for-lb11-75m |
| 1 | https://www.skysports.com/football/news/11669/12316877/ibrahima-konate-liverpool-sign-centre-back-from-rb-leipzig |
| 1 | https://www.skysports.com/football/news/11095/12364614/jack-grealish-to-man-city-top-10-most-expensive-premier-league-transfers-of-all-time |
| 1 | https://www.skysports.com/football/news/12682216/lucas-paqueta-signs-for-west-ham-from-lyon-in-club-record-lb51m-deal |
| 1 | https://www.skysports.com/football/news/12676352/record-summer-splurge-how-much-has-your-club-spent-so-far |
| 1 | https://www.skysports.com/football/news/11679/12632988/erling-haaland-man-city-confirm-signing-of-borussia-dortmund-striker-in-gbp51m-deal |
| 1 | https://www.skysports.com/football/news/11668/12799395/enzo-fernandez-to-chelsea-blues-agree-premier-league-record-lb105m-transfer-deal-for-benfica-midfielder |
| 1 | https://www.skysports.com/football/news/11095/12911312/james-maddison-tottenham-sign-england-midfielder-from-leicester-for-gbp40m-on-five-year-contract |
| 1 | https://www.skysports.com/football/news/12939945/moises-caicedo-chelsea-sign-brighton-midfielder-for-british-record-fee-of-lb115m |
| 1 | https://www.skysports.com/football/news/11669/12921344/fabinho-liverpool-give-midfielder-permission-to-complete-40m-move-to-saudi-side-al-ittihad |
| 1 | https://www.skysports.com/football/news/12912305/dominik-szoboszlai-liverpool-sign-midfielder-from-rb-leipzig-in-lb60m-deal |
| 1 | https://www.skysports.com/football/news/11661/12951665/matheus-nunes-man-city-sign-midfielder-from-wolves-in-lb53m-deal |
| 1 | https://www.skysports.com/football/news/11679/12944980/jeremy-doku-man-city-sign-belgium-winger-from-rennes-in-55-5m-deal |
| 1 | https://www.skysports.com/football/news/11095/12906867/mateo-kovacic-to-manchester-city-chelsea-midfielder-completes-move-to-premier-league-champions-in-30m-deal |
| 1 | https://www.skysports.com/football/news/12909187/josko-gvardiol-man-city-complete-lb77-6m-signing-of-rb-leipzig-and-croatia-defender |
| 1 | https://www.skysports.com/football/news/11095/12912518/andre-onana-manchester-united-seal-gbp47-2m-deal-for-inter-milan-goalkeeper |
| 1 | https://www.skysports.com/transfer/news/12930397/rasmus-hojlund-manchester-united-complete-gbp72m-deal-with-atalanta-for-denmark-forward |
| 1 | https://www.skysports.com/football/news/13205219/federico-chiesa-transfer-liverpool-complete-lb12-5m-deal-to-sign-winger-from-juventus |
| 1 | https://www.skysports.com/football/news/13401260/viktor-gyokeres-joins-arsenal-sporting-striker-completes-transfer-to-premier-league-club-signing-five-year-deal |
| 1 | https://www.skysports.com/football/news/30778/13394699/newcastle-transfer-news-anthony-elanga-completes-lb55m-move-to-champions-league-bound-side-from-nottingham-forest |
| 1 | https://www.skysports.com/football/news/13423132/senne-lammens-manchester-united-complete-lb18-2m-deal-for-royal-antwerp-goalkeeper |
| 1 | https://www.skysports.com/football/news/13423735/man-utd-transfer-news-a-look-into-how-the-red-devils-navigated-ruben-amorims-first-summer-window |
| 1 | https://www.skysports.com/football/news/11667/13399344/bryan-mbeumo-joins-man-utd-brentford-forward-completes-71m-transfer-to-premier-league-rivals |
| 1 | https://www.skysports.com/football/news/11095/13375784/man-utd-transfer-news-matheus-cunha-completes-62-5m-move-to-join-ruben-amorim-at-old-trafford-from-wolves |
| 1 | https://www.skysports.com/football/news/11661/13381232/rayan-cherki-transfer-news-man-city-agree-lb34m-deal-for-lyon-attacking-midfielder |
| 1 | https://www.skysports.com/football/news/13380667/rayan-ait-nouri-transfer-news-man-city-complete-36-3m-deal-for-wolves-defender |
| 1 | https://www.skysports.com/football/news/11095/13378750/tijjani-reijnders-transfer-news |
| 1 | https://www.skysports.com/football/news/13559730/sandro-tonali-tottenham-sign-italy-midfielder-in-club-record-lb100m-deal-from-newcastle |
| 1 | https://www.skysports.com/football/news/13575398/savio-transfer-news-tottenham-sign-winger-from-manchester-city-in-lb85m-deal |
