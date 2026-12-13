import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Settings from './Settings.jsx'
import { api } from '../services/api.js'

vi.mock('../services/api.js', () => ({
  api: {
    health: vi.fn(),
    getSettings: vi.fn(),
    updateSettings: vi.fn(),
    saveCredential: vi.fn(),
    deleteCredential: vi.fn(),
    testProvider: vi.fn(),
  },
}))

const ADAPTION_SETTINGS = {
  ai_provider: 'adaption',
  ai_model: 'deepseek-v4-flash',
  gemini_configured: false,
  groq_configured: false,
  adaption_configured: true,
  effective_provider: 'adaption',
}

const GEMINI_SETTINGS = {
  ...ADAPTION_SETTINGS,
  ai_provider: 'gemini',
  ai_model: 'gemini-2.0-flash',
  gemini_configured: true,
  effective_provider: 'gemini',
}

describe('Settings AI provider', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.localStorage.clear()
    window.sessionStorage.clear()
    api.health.mockResolvedValue({ status: 'ok', database_ok: true })
    api.getSettings.mockResolvedValue(ADAPTION_SETTINGS)
    api.updateSettings.mockResolvedValue(ADAPTION_SETTINGS)
    api.saveCredential.mockResolvedValue(GEMINI_SETTINGS)
    api.deleteCredential.mockResolvedValue({
      ...GEMINI_SETTINGS,
      gemini_configured: false,
    })
    api.testProvider.mockResolvedValue({
      ok: true,
      provider: 'gemini',
      model: 'gemini-2.0-flash',
      message: 'Connection successful.',
    })
  })

  it('defaults to Adaption and does not ask for an Adaption key', async () => {
    render(<Settings />)

    expect(await screen.findByRole('heading', { name: /settings/i })).toBeInTheDocument()
    expect(screen.getByLabelText(/select ai provider/i)).toHaveValue('adaption')
    expect(screen.getByText(/managed by gitshield/i)).toBeInTheDocument()
    expect(screen.queryByLabelText(/adaption api key/i)).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /remove saved key/i })
    ).not.toBeInTheDocument()
  })

  it('shows a password field with show/hide for Gemini and saves the key', async () => {
    const user = userEvent.setup()
    render(<Settings />)
    await screen.findByRole('heading', { name: /settings/i })

    await user.selectOptions(screen.getByLabelText(/select ai provider/i), 'gemini')
    const input = screen.getByLabelText(/gemini api key/i)
    expect(input).toHaveAttribute('type', 'password')

    await user.type(input, 'AIza-test-secret-123')
    await user.click(screen.getByRole('button', { name: /show api key/i }))
    expect(input).toHaveAttribute('type', 'text')
    await user.click(screen.getByRole('button', { name: /hide api key/i }))
    expect(input).toHaveAttribute('type', 'password')

    api.getSettings.mockResolvedValue(GEMINI_SETTINGS)
    api.updateSettings.mockResolvedValue(GEMINI_SETTINGS)
    await user.click(screen.getByRole('button', { name: /^save$/i }))

    expect(api.saveCredential).toHaveBeenCalledWith({
      provider: 'gemini',
      api_key: 'AIza-test-secret-123',
    })
    expect(api.updateSettings).toHaveBeenCalledWith({ ai_provider: 'gemini' })
    expect(await screen.findByText(/saved\. effective provider: gemini/i)).toBeInTheDocument()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
    expect(document.body.textContent).not.toContain('AIza-test-secret-123')
  })

  it('shows a Groq key field only when Groq is selected', async () => {
    const user = userEvent.setup()
    render(<Settings />)
    await screen.findByRole('heading', { name: /settings/i })

    await user.selectOptions(screen.getByLabelText(/select ai provider/i), 'groq')
    expect(screen.getByLabelText(/groq api key/i)).toHaveAttribute('type', 'password')
    expect(screen.queryByLabelText(/gemini api key/i)).not.toBeInTheDocument()
  })

  it('tests a draft key without persisting it from the browser', async () => {
    const user = userEvent.setup()
    render(<Settings />)
    await screen.findByRole('heading', { name: /settings/i })

    await user.selectOptions(screen.getByLabelText(/select ai provider/i), 'gemini')
    await user.type(screen.getByLabelText(/gemini api key/i), 'AIza-draft-key-456')
    await user.click(screen.getByRole('button', { name: /test connection/i }))

    expect(api.testProvider).toHaveBeenCalledWith({
      ai_provider: 'gemini',
      api_key: 'AIza-draft-key-456',
    })
    expect(api.saveCredential).not.toHaveBeenCalled()
    expect(await screen.findByText('Connection successful.')).toBeInTheDocument()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
  })

  it('removes a saved key and refreshes credential status', async () => {
    const user = userEvent.setup()
    api.getSettings
      .mockResolvedValueOnce(GEMINI_SETTINGS)
      .mockResolvedValue({ ...GEMINI_SETTINGS, gemini_configured: false })
    render(<Settings />)
    await screen.findByRole('heading', { name: /settings/i })

    await user.selectOptions(screen.getByLabelText(/select ai provider/i), 'gemini')
    expect(screen.getByText('Configured')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /remove saved key/i }))

    expect(api.deleteCredential).toHaveBeenCalledWith('gemini')
    expect(api.saveCredential).not.toHaveBeenCalled()
    expect(await screen.findByText('Gemini key removed.')).toBeInTheDocument()
    expect(await screen.findByText('Not configured')).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /remove saved key/i })
    ).not.toBeInTheDocument()
    expect(window.localStorage.length).toBe(0)
    expect(window.sessionStorage.length).toBe(0)
  })
})
