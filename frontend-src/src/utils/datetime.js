// Timestamps come from the server as UTC. SQLite's datetime('now') and
// Postgres NOW() both land without a usable timezone marker, and a naive
// string like "2026-10-01 14:30:00" is parsed as *local* time by the
// browser — which is exactly the bug that made tickets show UTC instead of
// local. These helpers parse the value as UTC explicitly, then render it in
// the viewer's local timezone.
//
// If a value arrives *with* an offset we respect it. Postgres can emit a
// bare 2-digit offset ("...+00") or a 4-digit one ("...+0300"); both are
// normalised to the "±HH:MM" form every browser accepts.

function toLocalDate(value) {
  if (!value) return null

  let s = String(value).trim()

  // Is there an actual time component? (date-only strings like "2026-10-01"
  // must not have their trailing "-01" mistaken for a timezone offset.)
  const hasTime = /[T ]\d{2}:\d{2}/.test(s)

  // Normalise the "date time" separator to the ISO "T".
  s = s.replace(' ', 'T')

  const endsWithZ = /[zZ]$/.test(s)
  const offsetMatch = hasTime ? s.match(/([+-])(\d{2})(?::?(\d{2}))?$/) : null

  let iso
  if (endsWithZ) {
    iso = s
  } else if (offsetMatch) {
    // Rebuild the offset as ±HH:MM so every engine parses it.
    const [, sign, hh, mm = '00'] = offsetMatch
    iso = s.slice(0, offsetMatch.index) + `${sign}${hh}:${mm}`
  } else {
    // Naive timestamp -> treat as UTC.
    iso = s + 'Z'
  }

  const d = new Date(iso)
  return isNaN(d.getTime()) ? null : d
}

const pad = (n) => String(n).padStart(2, '0')

// "YYYY-MM-DD HH:MM" in local time (keeps the old compact look).
export function fmtDateTime(value) {
  const d = toLocalDate(value)
  if (!d) return ''
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ` +
    `${pad(d.getHours())}:${pad(d.getMinutes())}`
  )
}

// "YYYY-MM-DD" in local time.
export function fmtDate(value) {
  const d = toLocalDate(value)
  if (!d) return ''
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

// "3 h ago" / "לפני 3 שעות" — for scanning lists. Pair it with the full
// timestamp in a title attribute so the exact time is one hover away.
export function fmtRelative(value, lang = 'en') {
  const d = toLocalDate(value)
  if (!d) return ''
  const diff = (d.getTime() - Date.now()) / 1000
  const abs = Math.abs(diff)
  const rtf = new Intl.RelativeTimeFormat(lang, { numeric: 'auto' })
  if (abs < 60) return rtf.format(Math.round(diff), 'second')
  if (abs < 3600) return rtf.format(Math.round(diff / 60), 'minute')
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), 'hour')
  if (abs < 86400 * 14) return rtf.format(Math.round(diff / 86400), 'day')
  return new Intl.DateTimeFormat(lang, { day: 'numeric', month: 'short', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' }).format(d)
}

// Short axis label for charts: "5 Nov".
export function fmtShortDate(value, lang = 'en') {
  // A bare calendar date is a day, not an instant — don't shift it by timezone.
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value ?? ''))
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : toLocalDate(value)
  if (!d) return String(value ?? '')
  return new Intl.DateTimeFormat(lang, { day: 'numeric', month: 'short' }).format(d)
}
