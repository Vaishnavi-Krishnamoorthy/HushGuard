import { MotionConfig } from 'framer-motion'
import { BrowserRouter } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { ProtectionProvider } from './context/ProtectionContext'
import { AppRouter } from './routes/AppRouter'

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <AuthProvider>
          <ProtectionProvider>
            <AppRouter />
          </ProtectionProvider>
        </AuthProvider>
      </BrowserRouter>
    </MotionConfig>
  )
}

export default App
