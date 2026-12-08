import axios from 'axios'
import type { ApiErrorBody, ApiErrorEnvelope } from '../types/api'

export class ApiClientError extends Error {
  status: number
  code: string
  details: { field?: string; reason: string }[]
  requestId?: string

  constructor(
    message: string,
    status: number,
    code = 'REQUEST_FAILED',
    details: { field?: string; reason: string }[] = [],
    requestId?: string,
  ) {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = code
    this.details = details
    this.requestId = requestId
  }
}

export function extractApiError(error: unknown): ApiClientError {
  if (error instanceof ApiClientError) {
    return error
  }

  if (axios.isAxiosError(error)) {
    const status = error.response?.status ?? 0
    const data = error.response?.data as Partial<ApiErrorEnvelope> | undefined
    const body: Partial<ApiErrorBody> | undefined = data?.error

    if (body?.message) {
      return new ApiClientError(
        body.message,
        status,
        body.code ?? 'API_ERROR',
        body.details ?? [],
        body.request_id,
      )
    }

    if (status === 0) {
      return new ApiClientError(
        'Cannot reach the HushGuard backend server. Verify VITE_API_BASE_URL and backend availability.',
        0,
        'NETWORK_UNREACHABLE',
      )
    }

    if (status === 404) {
      return new ApiClientError(
        'The requested endpoint or resource was not found on the server.',
        404,
        'NOT_FOUND',
      )
    }

    return new ApiClientError(
      error.message || 'An unexpected server error occurred.',
      status,
      `HTTP_${status}`,
    )
  }

  if (error instanceof Error) {
    return new ApiClientError(error.message, 0, 'UNKNOWN_ERROR')
  }

  return new ApiClientError('An unknown error occurred.', 0, 'UNKNOWN_ERROR')
}

export function formatErrorMessage(error: unknown): string {
  const parsed = extractApiError(error)
  if (parsed.details.length > 0) {
    const first = parsed.details[0]
    if (first.field) {
      return `${parsed.message} (${first.field}: ${first.reason})`
    }
    return `${parsed.message} (${first.reason})`
  }
  return parsed.message
}
