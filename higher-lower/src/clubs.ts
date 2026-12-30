// Club colours for the card bands: approximate, typed by hand, no crests. Unknown clubs get a stable fallback.
const COLOURS: Record<string, string> = {}

export function clubColour(name: string) {
  if (COLOURS[name]) return COLOURS[name]
  let h = 0
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360
  return `hsl(${h} 45% 38%)`
}
