import { useEffect, useRef } from 'react'

/**
 * The glyph field behind the hero (and behind the feature art panels).
 *
 * It draws digits on a coarse grid and uses a cheap noise function to cluster
 * them, which gives the same "data weather" look as the reference site
 * without any 3D dependency. The canvas is redrawn about eight times a
 * second, only while it is on screen, and it is drawn once (static) when the
 * visitor asks for reduced motion.
 */

const CELL = 22
const GLYPHS = '0123456789'

function noise(x, y, t) {
  return (
    Math.sin(x * 0.42 + t) * Math.cos(y * 0.53 - t * 0.7) +
    Math.sin((x + y) * 0.23 - t * 1.1) * 0.7 +
    Math.cos(x * 0.11 - y * 0.09 + t * 0.4) * 0.5
  )
}

export default function AsciiBackdrop({ className = '', animated = true, dim = false }) {
  const canvasRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return undefined
    // jsdom (used by the tests) has no canvas implementation and throws here.
    let ctx = null
    try {
      ctx = typeof canvas.getContext === 'function' ? canvas.getContext('2d') : null
    } catch {
      ctx = null
    }
    if (!ctx) return undefined

    const reduce =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    let frame = 0
    let timer = 0
    let t = 0
    let visible = true

    const render = () => {
      const parent = canvas.parentElement
      const width = parent ? parent.clientWidth : 0
      const height = parent ? parent.clientHeight : 0
      if (!width || !height) return

      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
        canvas.width = Math.floor(width * dpr)
        canvas.height = Math.floor(height * dpr)
      }

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, width, height)
      ctx.font = '12px "Geist Mono", ui-monospace, monospace'
      ctx.textBaseline = 'middle'

      const cols = Math.ceil(width / CELL)
      const rows = Math.ceil(height / CELL)

      for (let row = 0; row < rows; row += 1) {
        for (let col = 0; col < cols; col += 1) {
          const n = noise(col * 0.9, row * 0.9, t)
          const strength = (n + 2.2) / 4.4
          if (strength < 0.5) continue
          const alpha = Math.min(0.55, (strength - 0.5) * 1.5) * (dim ? 0.55 : 1)
          const glyph = GLYPHS[(col * 7 + row * 13 + Math.floor(t * 12)) % GLYPHS.length]
          ctx.fillStyle = `rgba(0, 255, 136, ${alpha.toFixed(3)})`
          ctx.fillText(glyph, col * CELL + (row % 2 ? 3 : 0), row * CELL)
        }
      }
    }

    const tick = () => {
      if (!visible || document.hidden) return
      t += 0.05
      render()
    }

    const start = () => {
      if (reduce || !animated) {
        render()
        return
      }
      render()
      timer = window.setInterval(tick, 130)
    }

    start()

    let observer
    if (typeof IntersectionObserver !== 'undefined') {
      observer = new IntersectionObserver((entries) => {
        visible = entries.some((entry) => entry.isIntersecting)
      })
      if (canvas.parentElement) observer.observe(canvas.parentElement)
    }

    const onResize = () => render()
    window.addEventListener('resize', onResize)

    return () => {
      window.clearInterval(timer)
      window.cancelAnimationFrame(frame)
      window.removeEventListener('resize', onResize)
      if (observer) observer.disconnect()
    }
  }, [animated, dim])

  return <canvas ref={canvasRef} className={`mkt-ascii ${className}`.trim()} aria-hidden="true" />
}
