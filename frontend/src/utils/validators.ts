export function validateEmail(email: string): string | null {
  const trimmed = email.trim()
  if (!trimmed) return 'Email address is required.'
  if (trimmed.length > 254) return 'Email address must be 254 characters or fewer.'
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
  if (!emailRegex.test(trimmed)) return 'Enter a valid email address.'
  return null
}

export function validatePassword(password: string): string | null {
  if (!password) return 'Password is required.'
  if (password.length < 12) return 'Password must be at least 12 characters long.'
  if (password.length > 128) return 'Password must be 128 characters or fewer.'
  return null
}

export function validateDisplayName(name: string): string | null {
  const trimmed = name.trim()
  if (!trimmed) return 'Display name is required.'
  if (trimmed.length > 80) return 'Display name must be 80 characters or fewer.'
  return null
}

export function validateE164Phone(phone: string): string | null {
  const trimmed = phone.trim()
  if (!trimmed) return null
  if (!/^\+[1-9]\d{6,14}$/.test(trimmed)) {
    return 'Phone number must be in E.164 format (e.g. +14155550123).'
  }
  return null
}
