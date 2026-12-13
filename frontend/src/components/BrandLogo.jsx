/**
 * The official GitShield brand assets from /public/brand.
 *
 * `full` includes the GitShield wordmark; `symbol` is the shield alone. The
 * files keep their own aspect ratio, and CSS only sets a height (or a matching
 * width and height for the square symbol), so the artwork is never stretched.
 */
const SOURCES = {
  full: '/brand/gitshield-logo.svg',
  symbol: '/brand/gitshield-symbol.svg',
}

export default function BrandLogo({
  variant = 'full',
  className = '',
  decorative = false,
  alt = 'GitShield',
}) {
  const key = variant === 'symbol' ? 'symbol' : 'full'
  const classes = ['brand-logo', `brand-logo--${key}`, className].filter(Boolean).join(' ')

  return (
    <img
      src={SOURCES[key]}
      alt={decorative ? '' : alt}
      aria-hidden={decorative ? 'true' : undefined}
      className={classes}
      draggable="false"
    />
  )
}
