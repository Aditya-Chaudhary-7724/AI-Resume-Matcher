// API client for the FastAPI backend.
// In development, Vite proxies /api to the backend (see vite.config.js).
// Set VITE_API_URL to call a backend on another origin.
const API_BASE = (import.meta.env?.VITE_API_URL || '').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

// Plain-language messages for form fields FastAPI reports as missing (e.g. an
// older backend that still requires job_description).
const MISSING_FIELD_MESSAGES = {
  job_description: 'Add a job description: paste the text or upload a file.',
  jd_file: 'Add a job description: paste the text or upload a file.',
  resume_file: 'Add a résumé: upload a file or paste the text.',
  resume_text: 'Add a résumé: upload a file or paste the text.',
}

const OFFLINE_MESSAGE =
  'Could not reach the analysis server. Make sure the backend is running (see the README for the start command).'

// The Vite dev proxy answers 502/503/504 itself when the backend is not running.
const GATEWAY_STATUSES = new Set([502, 503, 504])

export function errorMessage(body, status) {
  const detail = body?.detail
  if (detail === undefined && GATEWAY_STATUSES.has(status)) return OFFLINE_MESSAGE
  if (typeof detail === 'string') return detail
  // FastAPI validation errors are a list of { type, loc, msg }.
  if (Array.isArray(detail) && detail.length) {
    const messages = detail.map((d) => {
      const field = d.loc?.slice(-1)[0] ?? 'field'
      if (d.type === 'missing' && MISSING_FIELD_MESSAGES[field]) return MISSING_FIELD_MESSAGES[field]
      return `${field}: ${d.msg}`
    })
    return [...new Set(messages)].join('; ')
  }
  return `Request failed with status ${status}.`
}

export async function analyzeResume({ file, resumeText, jobDescription, jdFile, signal }) {
  const form = new FormData()
  if (jdFile) form.append('jd_file', jdFile)
  else form.append('job_description', jobDescription)
  if (file) form.append('resume_file', file)
  else form.append('resume_text', resumeText)

  let response
  try {
    response = await fetch(`${API_BASE}/api/analyze`, { method: 'POST', body: form, signal })
  } catch (err) {
    if (err.name === 'AbortError') throw err
    throw new ApiError(OFFLINE_MESSAGE, 0)
  }

  const body = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(errorMessage(body, response.status), response.status)
  return body
}

export async function checkHealth(signal) {
  const response = await fetch(`${API_BASE}/api/health`, { signal })
  if (!response.ok) throw new ApiError('Backend health check failed.', response.status)
  return response.json()
}

export async function fetchConfig(signal) {
  const response = await fetch(`${API_BASE}/api/config`, { signal })
  if (!response.ok) throw new ApiError('Could not load configuration.', response.status)
  return response.json()
}
