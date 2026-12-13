/**
 * The square mosaic tiles used beside the evidence cards and in the CTA.
 *
 * The pattern comes from a fixed seed, so it looks hand-placed and stays
 * identical on every render and every reload. It is decorative only.
 */

function seeded(seed) {
  let value = seed
  return () => {
    value = (value * 1664525 + 1013904223) % 4294967296
    return value / 4294967296
  }
}

export default function Mosaic({ seed = 7, cols = 12, rows = 8, label = '' }) {
  const random = seeded(seed)
  const cells = []

  for (let row = 0; row < rows; row += 1) {
    for (let col = 0; col < cols; col += 1) {
      const on = random() > 0.68
      cells.push({ on, opacity: on ? 0.1 + random() * 0.34 : 0 })
    }
  }

  return (
    <div
      className="mkt-mosaic"
      role={label ? 'img' : undefined}
      aria-label={label || undefined}
      aria-hidden={label ? undefined : 'true'}
    >
      <div className="mkt-mosaic-grid" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}>
        {cells.map((cell, index) => (
          <span
            // eslint-disable-next-line react/no-array-index-key
            key={index}
            className="mkt-mosaic-cell"
            style={cell.on ? { background: `rgba(0, 255, 136, ${cell.opacity.toFixed(2)})` } : undefined}
          />
        ))}
      </div>
    </div>
  )
}
