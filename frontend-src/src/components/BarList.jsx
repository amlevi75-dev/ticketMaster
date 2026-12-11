/**
 * A ranked horizontal bar list — label, bar, value — in plain HTML.
 *
 * Used instead of pie charts for category/room breakdowns: lengths compare
 * far more accurately than angles, labels stay in readable ink rather than
 * the slice colour, and screen readers get a real list.
 */
export default function BarList({ items, color = 'var(--primary)', max, formatValue = (v) => v }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value))
  return (
    <ul className="barlist">
      {items.map((i) => (
        <li key={i.label} className="barlist-row">
          <span className="barlist-label">{i.label}</span>
          <span className="barlist-track" aria-hidden="true">
            <span
              className="barlist-fill"
              style={{ width: `${(i.value / top) * 100}%`, background: i.color || color }}
            />
          </span>
          <span className="barlist-value">{formatValue(i.value)}</span>
        </li>
      ))}
    </ul>
  )
}
