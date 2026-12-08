import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { LoadingState } from '../components/common/LoadingState'
import { AppLayout } from '../layouts/AppLayout'
import { PublicLayout } from '../layouts/PublicLayout'
import { ProtectedRoute } from './ProtectedRoute'

const LandingPage = lazy(() =>
  import('../pages/LandingPage').then((m) => ({ default: m.LandingPage })),
)
const RegisterPage = lazy(() =>
  import('../pages/RegisterPage').then((m) => ({ default: m.RegisterPage })),
)
const LoginPage = lazy(() =>
  import('../pages/LoginPage').then((m) => ({ default: m.LoginPage })),
)
const VerifyEmailPage = lazy(() =>
  import('../pages/VerifyEmailPage').then((m) => ({ default: m.VerifyEmailPage })),
)
const DashboardPage = lazy(() =>
  import('../pages/DashboardPage').then((m) => ({ default: m.DashboardPage })),
)
const ProtectionModePage = lazy(() =>
  import('../pages/ProtectionModePage').then((m) => ({ default: m.ProtectionModePage })),
)
const EmergencyAlertPage = lazy(() =>
  import('../pages/EmergencyAlertPage').then((m) => ({ default: m.EmergencyAlertPage })),
)
const ContactsPage = lazy(() =>
  import('../pages/ContactsPage').then((m) => ({ default: m.ContactsPage })),
)
const LiveLocationPage = lazy(() =>
  import('../pages/LiveLocationPage').then((m) => ({ default: m.LiveLocationPage })),
)
const EmergencyHistoryPage = lazy(() =>
  import('../pages/EmergencyHistoryPage').then((m) => ({ default: m.EmergencyHistoryPage })),
)
const PrivacySettingsPage = lazy(() =>
  import('../pages/PrivacySettingsPage').then((m) => ({ default: m.PrivacySettingsPage })),
)
const ProfilePage = lazy(() =>
  import('../pages/ProfilePage').then((m) => ({ default: m.ProfilePage })),
)

export function AppRouter() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[#07080a] flex items-center justify-center p-6">
          <LoadingState label="Loading HushGuard view..." />
        </div>
      }
    >
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<LandingPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/verify-email" element={<VerifyEmailPage />} />
        </Route>

        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/protection" element={<ProtectionModePage />} />
            <Route path="/emergency" element={<EmergencyAlertPage />} />
            <Route path="/emergency/:eventId" element={<EmergencyAlertPage />} />
            <Route path="/contacts" element={<ContactsPage />} />
            <Route path="/location" element={<LiveLocationPage />} />
            <Route path="/history" element={<EmergencyHistoryPage />} />
            <Route path="/privacy" element={<PrivacySettingsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
