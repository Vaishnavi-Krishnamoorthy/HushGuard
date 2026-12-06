import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { CheckCircle2, Edit3, Mail, Phone, Plus, Trash2, Users, X } from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { GlassCard } from '../components/common/GlassCard'
import { LoadingState } from '../components/common/LoadingState'
import { StatusBadge } from '../components/common/StatusBadge'
import { contactsService } from '../services/contactsService'
import type { NotificationChannel, TrustedContact } from '../types/api'
import { formatErrorMessage } from '../utils/errors'
import { formatDateTime } from '../utils/formatters'
import { validateDisplayName, validateE164Phone, validateEmail } from '../utils/validators'

const CHANNELS: NotificationChannel[] = ['sms', 'email', 'push']

interface ContactFormState {
  display_name: string
  phone_number_e164: string
  email: string
  relationship: string
  notification_channels: NotificationChannel[]
}

const EMPTY_FORM: ContactFormState = {
  display_name: '',
  phone_number_e164: '',
  email: '',
  relationship: '',
  notification_channels: ['sms'],
}

export function ContactsPage() {
  const [contacts, setContacts] = useState<TrustedContact[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState<ContactFormState>(EMPTY_FORM)

  const loadContacts = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await contactsService.listContacts(1, 25)
      setContacts(res.items)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadContacts()
  }, [loadContacts])

  function openCreateForm() {
    setEditingId(null)
    setForm(EMPTY_FORM)
    setError(null)
    setShowForm(true)
  }

  function openEditForm(contact: TrustedContact) {
    setEditingId(contact.id)
    setForm({
      display_name: contact.display_name,
      phone_number_e164: contact.phone_number_e164 ?? '',
      email: contact.email ?? '',
      relationship: contact.relationship ?? '',
      notification_channels:
        contact.notification_channels.length > 0 ? contact.notification_channels : ['sms'],
    })
    setError(null)
    setShowForm(true)
  }

  function toggleChannel(channel: NotificationChannel) {
    setForm((prev) => {
      const exists = prev.notification_channels.includes(channel)
      const next = exists
        ? prev.notification_channels.filter((c) => c !== channel)
        : [...prev.notification_channels, channel]
      return { ...prev, notification_channels: next }
    })
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)

    const nameErr = validateDisplayName(form.display_name)
    if (nameErr) return setError(nameErr)

    const phoneTrimmed = form.phone_number_e164.trim()
    const emailTrimmed = form.email.trim()

    if (!phoneTrimmed && !emailTrimmed) {
      return setError('Provide at least a phone number (E.164) or an email address.')
    }

    if (phoneTrimmed) {
      const phoneErr = validateE164Phone(phoneTrimmed)
      if (phoneErr) return setError(phoneErr)
    }
    if (emailTrimmed) {
      const emailErr = validateEmail(emailTrimmed)
      if (emailErr) return setError(emailErr)
    }
    if (form.notification_channels.length === 0) {
      return setError('Select at least one notification channel.')
    }

    setSaving(true)
    try {
      const payload = {
        display_name: form.display_name.trim(),
        phone_number_e164: phoneTrimmed || null,
        email: emailTrimmed ? emailTrimmed.toLowerCase() : null,
        relationship: form.relationship.trim() || null,
        notification_channels: form.notification_channels,
      }

      if (editingId) {
        const updated = await contactsService.updateContact(editingId, payload)
        setContacts((prev) => prev.map((c) => (c.id === editingId ? updated : c)))
      } else {
        const created = await contactsService.createContact(payload)
        setContacts((prev) => [created, ...prev])
      }
      setShowForm(false)
      setEditingId(null)
      setForm(EMPTY_FORM)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  async function handleDelete(contactId: string) {
    setError(null)
    try {
      await contactsService.deleteContact(contactId)
      setContacts((prev) => prev.filter((c) => c.id !== contactId))
    } catch (err) {
      setError(formatErrorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Trusted Contacts</h1>
          <p className="text-xs text-zinc-400 mt-1">
            Add up to 10 trusted emergency contacts. Contacts must verify channels out-of-band
            before receiving SMS or push alerts.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateForm}
          disabled={contacts.length >= 10}
          className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 transition-colors cursor-pointer disabled:opacity-50 self-start"
        >
          <Plus className="h-4 w-4" />
          Add Contact ({contacts.length}/10)
        </button>
      </div>

      {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}

      {showForm ? (
        <GlassCard className="p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">
              {editingId ? 'Edit Trusted Contact' : 'New Trusted Contact'}
            </h2>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white cursor-pointer"
              aria-label="Close form"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {editingId ? (
            <p className="text-xs text-amber-300 bg-amber-950/30 border border-amber-500/25 rounded-xl px-3.5 py-2">
              Note: Changing a phone number or email clears that channel&apos;s verification until
              re-verified.
            </p>
          ) : null}

          <form onSubmit={(e) => void handleSubmit(e)} className="grid sm:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label htmlFor="contact-name" className="block text-xs font-medium text-zinc-300">
                Full Name *
              </label>
              <input
                id="contact-name"
                type="text"
                required
                maxLength={80}
                value={form.display_name}
                onChange={(e) => setForm({ ...form, display_name: e.target.value })}
                placeholder="Alex Morgan"
                className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2 text-sm text-white focus:border-red-500/60 focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="contact-relationship"
                className="block text-xs font-medium text-zinc-300"
              >
                Relationship
              </label>
              <input
                id="contact-relationship"
                type="text"
                maxLength={40}
                value={form.relationship}
                onChange={(e) => setForm({ ...form, relationship: e.target.value })}
                placeholder="Family / Friend / Partner"
                className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2 text-sm text-white focus:border-red-500/60 focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="contact-phone" className="block text-xs font-medium text-zinc-300">
                Phone Number (E.164)
              </label>
              <input
                id="contact-phone"
                type="tel"
                value={form.phone_number_e164}
                onChange={(e) => setForm({ ...form, phone_number_e164: e.target.value })}
                placeholder="+14155550124"
                className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2 text-sm font-mono text-white focus:border-red-500/60 focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="contact-email" className="block text-xs font-medium text-zinc-300">
                Email Address
              </label>
              <input
                id="contact-email"
                type="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                placeholder="alex@example.com"
                className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2 text-sm text-white focus:border-red-500/60 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2 space-y-2">
              <span className="block text-xs font-medium text-zinc-300">
                Notification Channels *
              </span>
              <div className="flex flex-wrap gap-2">
                {CHANNELS.map((ch) => {
                  const active = form.notification_channels.includes(ch)
                  return (
                    <button
                      key={ch}
                      type="button"
                      onClick={() => toggleChannel(ch)}
                      className={`rounded-xl px-3.5 py-1.5 text-xs font-semibold uppercase border transition-colors cursor-pointer ${
                        active
                          ? 'bg-red-500/15 border-red-500/40 text-red-200'
                          : 'bg-zinc-950/60 border-white/10 text-zinc-400 hover:text-white'
                      }`}
                    >
                      {ch}
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="sm:col-span-2 flex justify-end gap-2.5 pt-2">
              <button
                type="button"
                onClick={() => setShowForm(false)}
                className="rounded-xl border border-white/10 px-4 py-2 text-xs font-medium text-zinc-300 hover:bg-white/5 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-xl bg-red-600 px-5 py-2 text-xs font-semibold text-white hover:bg-red-500 cursor-pointer disabled:opacity-50"
              >
                {saving ? 'Saving...' : editingId ? 'Save Changes' : 'Create Contact'}
              </button>
            </div>
          </form>
        </GlassCard>
      ) : null}

      {loading ? (
        <GlassCard className="p-6">
          <LoadingState label="Loading trusted contacts..." />
        </GlassCard>
      ) : contacts.length === 0 ? (
        <GlassCard className="p-6">
          <EmptyState
            icon={<Users className="h-6 w-6" />}
            title="No Trusted Contacts Yet"
            description="Add people you trust to receive emergency notifications and scoped live GPS shares during active alerts."
            action={
              <button
                type="button"
                onClick={openCreateForm}
                className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 cursor-pointer"
              >
                <Plus className="h-4 w-4" />
                Add First Contact
              </button>
            }
          />
        </GlassCard>
      ) : (
        <div className="grid md:grid-cols-2 gap-4">
          {contacts.map((contact) => (
            <GlassCard key={contact.id} className="p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-base font-semibold text-white">{contact.display_name}</h3>
                    <p className="text-xs text-zinc-400">
                      {contact.relationship || 'Trusted Contact'} · Added{' '}
                      {formatDateTime(contact.created_at)}
                    </p>
                  </div>
                  <StatusBadge
                    tone={contact.verified_channels.length > 0 ? 'success' : 'warning'}
                  >
                    {contact.verified_channels.length > 0 ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" />
                        Verified ({contact.verified_channels.join(', ').toUpperCase()})
                      </>
                    ) : (
                      'Unverified'
                    )}
                  </StatusBadge>
                </div>

                <div className="space-y-1 text-xs text-zinc-300">
                  {contact.phone_number_e164 ? (
                    <div className="flex items-center gap-2 font-mono">
                      <Phone className="h-3.5 w-3.5 text-zinc-500" />
                      <span>{contact.phone_number_e164}</span>
                    </div>
                  ) : null}
                  {contact.email ? (
                    <div className="flex items-center gap-2">
                      <Mail className="h-3.5 w-3.5 text-zinc-500" />
                      <span>{contact.email}</span>
                    </div>
                  ) : null}
                </div>

                <div className="flex flex-wrap gap-1.5 pt-1">
                  {contact.notification_channels.map((ch) => (
                    <span
                      key={ch}
                      className="rounded-md bg-white/[0.04] border border-white/[0.08] px-2 py-0.5 text-[10px] font-semibold uppercase text-zinc-300"
                    >
                      {ch}
                    </span>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-white/[0.06] pt-3">
                <button
                  type="button"
                  onClick={() => openEditForm(contact)}
                  className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium text-zinc-300 hover:bg-white/10 hover:text-white transition-colors cursor-pointer"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  Edit
                </button>
                <button
                  type="button"
                  onClick={() => void handleDelete(contact.id)}
                  className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium text-red-300 hover:bg-red-500/15 transition-colors cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Remove
                </button>
              </div>
            </GlassCard>
          ))}
        </div>
      )}
    </div>
  )
}
