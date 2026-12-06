import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../context/AuthContext'
import { ProtectionProvider } from '../context/ProtectionContext'
import { AppRouter } from '../routes/AppRouter'
import { systemService } from '../services/systemService'
import { authService } from '../services/authService'
import { contactsService } from '../services/contactsService'
import { emergencyService } from '../services/emergencyService'
import { notificationService } from '../services/notificationService'
import { locationService } from '../services/locationService'
import { privacyService } from '../services/privacyService'
import { userService } from '../services/userService'
import { apiClient, clearSessionTokens, getAccessToken, setSessionTokens } from '../services/apiClient'
import { validateE164Phone, validateEmail, validatePassword } from '../utils/validators'

vi.mock('leaflet', () => {
  const mapInstance = {
    setView: vi.fn().mockReturnThis(),
    getZoom: vi.fn(() => 15),
    remove: vi.fn(),
  }
  const layer = {
    addTo: vi.fn().mockReturnThis(),
    setLatLng: vi.fn().mockReturnThis(),
    setStyle: vi.fn().mockReturnThis(),
    setRadius: vi.fn().mockReturnThis(),
    bindPopup: vi.fn().mockReturnThis(),
    remove: vi.fn(),
  }
  return {
    default: {
      map: vi.fn(() => mapInstance),
      tileLayer: vi.fn(() => layer),
      circleMarker: vi.fn(() => layer),
      circle: vi.fn(() => layer),
      polyline: vi.fn(() => layer),
    },
  }
})

function renderAtRoute(route: string) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <ProtectionProvider>
          <AppRouter />
        </ProtectionProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('HushGuard validators', () => {
  it('enforces 12-128 character password policy and email format', () => {
    expect(validateEmail('bad-email')).toBeTruthy()
    expect(validateEmail('person@example.com')).toBeNull()
    expect(validatePassword('short123')).toBeTruthy()
    expect(validatePassword('a-strong-unique-passphrase')).toBeNull()
    expect(validateE164Phone('4155550123')).toBeTruthy()
    expect(validateE164Phone('+14155550123')).toBeNull()
  })
})

describe('HushGuard public & protected routing', () => {
  beforeEach(() => {
    clearSessionTokens()
    vi.restoreAllMocks()
    vi.spyOn(systemService, 'checkHealth').mockResolvedValue({ status: 'ok' })
  })

  it('renders the Landing page cleanly', async () => {
    renderAtRoute('/')
    expect(
      await screen.findByText(/Silent protection\./i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()
    expect(screen.getByText(/Create Safety Account/i)).toBeInTheDocument()
  })

  it('renders Registration, Login, and Email Verification pages', async () => {
    renderAtRoute('/register')
    expect(
      await screen.findByText(/Create HushGuard Account/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()

    renderAtRoute('/login')
    expect(
      await screen.findByText(/Sign In to HushGuard/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()

    renderAtRoute('/verify-email')
    expect(
      await screen.findByText(/Email Verification/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()
  })

  it('preserves an email verification token through sign-in and verifies it', async () => {
    const unverifiedUser = {
      id: 'user-verify',
      email: 'sam@example.com',
      email_verified: false,
      display_name: 'Sam',
      created_at: '2026-12-06T10:00:00Z',
    }
    const loginSpy = vi.spyOn(authService, 'login').mockResolvedValue({
      access_token: 'access-token',
      refresh_token: 'refresh-token',
      token_type: 'Bearer',
      expires_in: 900,
      user: unverifiedUser,
    })
    const verifySpy = vi.spyOn(authService, 'verifyEmail').mockResolvedValue({
      verified: true,
      message: 'Email verified.',
    })
    vi.spyOn(authService, 'getMe').mockResolvedValue({ ...unverifiedUser, email_verified: true })

    const { userEvent } = await import('@testing-library/user-event')
    const user = userEvent.setup()
    renderAtRoute('/verify-email?token=one-time-verification-token')

    await user.click(await screen.findByRole('link', { name: /Sign In to Verify/i }))
    await user.type(screen.getByLabelText(/Email Address/i), 'sam@example.com')
    await user.type(screen.getByLabelText(/Password/i), 'a-strong-unique-passphrase')
    await user.click(screen.getByRole('button', { name: /Sign In/i }))

    const verifyButton = await screen.findByRole('button', { name: /Verify Token/i })
    expect(screen.getByLabelText(/Verification Token/i)).toHaveValue(
      'one-time-verification-token',
    )
    await user.click(verifyButton)

    expect(loginSpy).toHaveBeenCalledWith({
      email: 'sam@example.com',
      password: 'a-strong-unique-passphrase',
    })
    expect(verifySpy).toHaveBeenCalledWith('one-time-verification-token')
    expect(await screen.findByText(/Your email address is verified/i)).toBeInTheDocument()
  })

  it('redirects unauthenticated users away from private routes to /login', async () => {
    renderAtRoute('/dashboard')
    expect(await screen.findByText(/Sign In to HushGuard/i)).toBeInTheDocument()
  })
})

describe('HushGuard authenticated pages and safety honesty checks', () => {
  beforeEach(() => {
    clearSessionTokens()
    vi.restoreAllMocks()
    setSessionTokens('access-jwt', 'refresh-opaque')

    vi.spyOn(systemService, 'checkHealth').mockResolvedValue({ status: 'ok' })
    vi.spyOn(authService, 'getMe').mockResolvedValue({
      id: 'user-1',
      email: 'sam@example.com',
      email_verified: true,
      display_name: 'Sam',
      created_at: '2026-12-06T10:00:00Z',
    })
    // Mock apiClient refresh flow via rotateRefreshToken indirectly by mocking getRefreshToken/axios?
    // Actually AuthProvider calls rotateRefreshToken which uses refreshClient.
    // Let's mock contacts/emergencies/etc. and test login flow or mock apiClient.
  })

  it('logs in cleanly without storing password in localStorage and navigates across safety pages', async () => {
    clearSessionTokens()
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValueOnce({
      data: {
        access_token: 'jwt-123',
        refresh_token: 'rt-123',
        token_type: 'Bearer',
        expires_in: 900,
        user: {
          id: 'user-1',
          email: 'sam@example.com',
          email_verified: true,
          display_name: 'Sam',
          created_at: '2026-12-06T10:00:00Z',
        },
      },
    })
    vi.spyOn(contactsService, 'listContacts').mockResolvedValue({
      items: [],
      page: 1,
      page_size: 10,
      total: 0,
    })
    vi.spyOn(emergencyService, 'listEmergencies').mockResolvedValue({
      items: [],
      page: 1,
      page_size: 10,
      total: 0,
    })
    vi.spyOn(notificationService, 'listNotifications').mockResolvedValue({
      items: [],
      page: 1,
      page_size: 8,
      total: 0,
    })
    vi.spyOn(privacyService, 'getConsents').mockResolvedValue({ items: [] })
    vi.spyOn(privacyService, 'getSettings').mockResolvedValue({
      audio_retention_days: 7,
      location_history_retention_days: 7,
      updated_at: '2026-12-06T10:00:00Z',
    })
    vi.spyOn(locationService, 'getCurrentLocation').mockResolvedValue(null)
    vi.spyOn(locationService, 'getLocationHistory').mockResolvedValue({
      items: [],
      page: 1,
      page_size: 25,
      total: 0,
    })
    vi.spyOn(userService, 'getProfile').mockResolvedValue({
      display_name: 'Sam',
      phone_number_e164: null,
      locale: 'en',
      timezone: 'Asia/Kolkata',
      updated_at: '2026-12-06T10:00:00Z',
    })

    const { userEvent } = await import('@testing-library/user-event')
    const user = userEvent.setup()

    renderAtRoute('/login')
    await user.type(screen.getByLabelText(/Email Address/i), 'sam@example.com')
    await user.type(screen.getByLabelText(/Password/i), 'super-secret-password-123')
    await user.click(screen.getByRole('button', { name: /Sign In/i }))

    // Dashboard loads real empty states without fake emergencies
    expect(
      await screen.findByText(/Safety Command — Sam/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()
    expect(await screen.findByText(/No Emergency Events Recorded/i)).toBeInTheDocument()
    expect(postSpy).toHaveBeenCalledWith('/api/v1/auth/login', {
      email: 'sam@example.com',
      password: 'super-secret-password-123',
    })
    expect(getAccessToken()).toBe('jwt-123')
    expect(window.localStorage?.getItem('password')).toBeFalsy()
    expect(sessionStorage.getItem('hushguard.session.rt')).toBe('rt-123')

    const mainNav = screen.getByRole('navigation', { name: /Main navigation/i })

    // Navigate to Protection Mode and verify honest Android status
    await user.click(within(mainNav).getByRole('link', { name: /Protection Mode/i }))
    expect(
      await screen.findByText(/Android Monitoring Service/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()
    expect(screen.getByText(/NOT CONNECTED/i)).toBeInTheDocument()

    // Navigate to Emergency Alert and verify no fake emergencies
    await user.click(within(mainNav).getByRole('link', { name: /Emergency Alert/i }))
    expect(
      await screen.findByText(/No Active Emergency Detected/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()

    // Navigate to Live Location and verify no hardcoded coordinates
    await user.click(within(mainNav).getByRole('link', { name: /Live Location/i }))
    expect(
      await screen.findByText(/No Live Coordinates Available/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()

    // Navigate to Trusted Contacts, History, Privacy, Profile
    await user.click(within(mainNav).getByRole('link', { name: /Trusted Contacts/i }))
    expect(
      await screen.findByText(/No Trusted Contacts Yet/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()

    await user.click(within(mainNav).getByRole('link', { name: /Emergency History/i }))
    expect(
      await screen.findByText(/No Matching Emergency Events/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()

    await user.click(within(mainNav).getByRole('link', { name: /Privacy & Consent/i }))
    expect(
      await screen.findByText(/Explicit Consent Registry/i, {}, { timeout: 5000 }),
    ).toBeInTheDocument()

    await user.click(within(mainNav).getByRole('link', { name: /Profile/i }))
    await waitFor(
      () => {
        expect(screen.getByText(/Account Identity/i)).toBeInTheDocument()
      },
      { timeout: 5000 },
    )
  })
})
