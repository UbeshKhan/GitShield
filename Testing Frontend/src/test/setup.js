import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Each test renders into document.body; explicitly tear it down so queries in
// the next test do not see leftover buttons/elements from the previous render.
afterEach(() => {
  cleanup()
})
