// Club colours for the card bands: approximate, typed by hand, no crests. Unknown clubs get a stable fallback.
const COLOURS: Record<string, string> = {
  'Manchester United': '#da291c', Liverpool: '#c8102e', 'Manchester City': '#6cabdd', Arsenal: '#ef0107',
  Chelsea: '#034694', 'Tottenham Hotspur': '#edeff2', 'Newcastle United': '#b8b8b8', 'Aston Villa': '#670e36',
  'West Ham United': '#7a263a', Everton: '#003399', 'Brighton & Hove Albion': '#0057b8', 'Crystal Palace': '#1b458f',
  'Wolverhampton Wanderers': '#fdb913', 'Nottingham Forest': '#dd0000', Bournemouth: '#b50e12', Brentford: '#e30613',
  Fulham: '#e6e6e6', 'Leicester City': '#003090', Southampton: '#d71920', Burnley: '#6c1d45', Sunderland: '#eb172b',
  'Ipswich Town': '#3a64a3', Middlesbrough: '#e11b22', 'West Bromwich Albion': '#122f67', 'Blackburn Rovers': '#009ee0',
  'Real Madrid': '#febe10', Barcelona: '#a50044', 'Atlético Madrid': '#cb3524', 'Real Sociedad': '#0067b1',
  'Bayern Munich': '#dc052d', 'Borussia Dortmund': '#fde100', 'RB Leipzig': '#dd0741', 'Bayer Leverkusen': '#e32221',
  'Eintracht Frankfurt': '#e1000f', Stuttgart: '#e32219', Juventus: '#f5f5f5', 'Inter Milan': '#0068a8',
  'AC Milan': '#fb090b', Napoli: '#12a0d7', Roma: '#8e1f2f', Atalanta: '#1e71b8', Bologna: '#a21c26',
  'Paris Saint-Germain': '#004170', Lyon: '#14387f', Monaco: '#e51b22', Lille: '#e01e13', Rennes: '#e13327',
  Ajax: '#d2122e', 'PSV Eindhoven': '#ed1c24', Benfica: '#e83030', Porto: '#00428c', 'Sporting CP': '#008057',
  'Al-Hilal': '#0057b8', 'Al-Nassr': '#fcd116', 'River Plate': '#e30613', Palmeiras: '#006437',
}

export function clubColour(name: string) {
  if (COLOURS[name]) return COLOURS[name]
  let h = 0
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360
  return `hsl(${h} 45% 38%)`
}
