import { afterEach, describe, expect, it, vi } from 'vitest'
import { analyzeResume, errorMessage } from '../services/api.js'

const jsonResponse = (body, status = 200) => ({ ok: status < 400, status, json: async () => body })

// Calls analyzeResume with a stubbed fetch and returns the FormData it sent.
async function sentForm(args) {
  const fetchMock = vi.fn(async () => jsonResponse({ overall_match_score: 50 }))
  vi.stubGlobal('fetch', fetchMock)
  await analyzeResume(args)
  expect(fetchMock).toHaveBeenCalledOnce()
  const [url, init] = fetchMock.mock.calls[0]
  expect(url).toMatch(/\/api\/analyze$/)
  return init.body
}

afterEach(() => vi.unstubAllGlobals())

describe('analyzeResume request body', () => {
  const resume = new File(['%PDF-1.7'], 'cv.pdf', { type: 'application/pdf' })
  const jd = new File(['We need a Python developer.'], 'job.txt', { type: 'text/plain' })

  it('sends jd_file and not job_description in upload mode', async () => {
    const form = await sentForm({ file: resume, jdFile: jd, jobDescription: 'stale pasted text' })
    expect(form.has('jd_file')).toBe(true)
    expect(form.get('jd_file').name).toBe('job.txt')
    expect(form.has('job_description')).toBe(false)
    expect(form.get('resume_file').name).toBe('cv.pdf')
    expect(form.has('resume_text')).toBe(false)
  })

  it('sends job_description and not jd_file in paste mode', async () => {
    const form = await sentForm({ resumeText: 'resume text', jdFile: null, jobDescription: 'pasted job' })
    expect(form.get('job_description')).toBe('pasted job')
    expect(form.has('jd_file')).toBe(false)
    expect(form.get('resume_text')).toBe('resume text')
  })

  it('keeps working for callers that never pass jdFile', async () => {
    const form = await sentForm({ resumeText: 'resume text', jobDescription: 'pasted job' })
    expect(form.get('job_description')).toBe('pasted job')
    expect(form.has('jd_file')).toBe(false)
  })
})

describe('errorMessage', () => {
  it('turns a missing job description into a plain-language message', () => {
    const body = { detail: [{ type: 'missing', loc: ['body', 'job_description'], msg: 'Field required' }] }
    expect(errorMessage(body, 422)).toBe('Add a job description: paste the text or upload a file.')
  })

  it('keeps string details and other validation errors as they are', () => {
    expect(errorMessage({ detail: 'The PDF has no pages.' }, 422)).toBe('The PDF has no pages.')
    const other = { detail: [{ type: 'string_too_long', loc: ['body', 'resume_text'], msg: 'Too long' }] }
    expect(errorMessage(other, 422)).toBe('resume_text: Too long')
    expect(errorMessage(null, 500)).toBe('Request failed with status 500.')
  })

  it('explains a gateway error from the dev proxy as an unreachable backend', () => {
    expect(errorMessage(null, 502)).toMatch(/Could not reach the analysis server/)
    expect(errorMessage({}, 504)).toMatch(/backend is running/)
    // A real error body from the server still wins.
    expect(errorMessage({ detail: 'Busy' }, 503)).toBe('Busy')
  })
})
