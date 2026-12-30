const PREFIX = 'hl1:'

// Storage can be blocked (private mode, some in-app browsers). The game then simply runs without memory.
export function load<T>(key: string): T | null {
  try {
    return JSON.parse(localStorage.getItem(PREFIX + key) ?? 'null')
  } catch {
    return null
  }
}

export function save(key: string, value: unknown) {
  try {
    localStorage.setItem(PREFIX + key, JSON.stringify(value))
  } catch {
    // blocked or full: nothing useful to do
  }
}
