// Client-side validation. The backend repeats every check, so these rules only
// give users fast feedback; they are not a security boundary.

export const MAX_FILE_SIZE_MB = 5
export const MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
export const ALLOWED_EXTENSIONS = ['.pdf', '.docx']
export const JD_ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.txt']
export const MIN_RESUME_CHARS = 50
export const MIN_RESUME_WORDS = 10
export const MIN_JD_CHARS = 50
export const MIN_JD_WORDS = 10

export function getExtension(filename = '') {
  const idx = filename.lastIndexOf('.')
  return idx === -1 ? '' : filename.slice(idx).toLowerCase()
}

export function countWords(text = '') {
  return (text.trim().match(/\S+/g) || []).length
}

function checkFile(file, { allowed, types, label }) {
  if (!file) return null
  const ext = getExtension(file.name)
  if (ext === '.doc') {
    return `Legacy .doc files are not supported. Save your ${label} as .docx or PDF.`
  }
  if (!allowed.includes(ext)) {
    return `Unsupported file type "${ext || 'unknown'}". Please upload a ${types} file.`
  }
  if (file.size === 0) return 'The selected file is empty.'
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return `The file is ${(file.size / 1024 / 1024).toFixed(1)} MB. The maximum size is ${MAX_FILE_SIZE_MB} MB.`
  }
  return null
}

export function validateFile(file) {
  return checkFile(file, { allowed: ALLOWED_EXTENSIONS, types: 'PDF or DOCX', label: 'resume' })
}

export function validateJobFile(file) {
  return checkFile(file, { allowed: JD_ALLOWED_EXTENSIONS, types: 'PDF, DOCX or TXT', label: 'job description' })
}

export function validateResumeText(text) {
  const trimmed = (text || '').trim()
  if (!trimmed) return 'Please upload a resume or paste your resume text.'
  if (trimmed.length < MIN_RESUME_CHARS || countWords(trimmed) < MIN_RESUME_WORDS) {
    return `The resume text is too short. Please paste at least ${MIN_RESUME_WORDS} words (${MIN_RESUME_CHARS} characters).`
  }
  return null
}

export function validateJobDescription(text) {
  const trimmed = (text || '').trim()
  if (!trimmed) return 'Please paste a job description.'
  if (trimmed.length < MIN_JD_CHARS || countWords(trimmed) < MIN_JD_WORDS) {
    return `The job description is too short to analyze. Please provide at least ${MIN_JD_WORDS} words.`
  }
  return null
}

/** Validate the whole form. Returns { resume, job } error messages (null when valid). */
export function validateForm({ mode, file, resumeText, jobDescription, jdMode, jdFile }) {
  let resume
  if (mode === 'file') resume = file ? validateFile(file) : 'Please choose a PDF or DOCX resume.'
  else resume = validateResumeText(resumeText)
  let job
  if (jdMode === 'file') job = jdFile ? validateJobFile(jdFile) : 'Please choose a PDF, DOCX or TXT job description.'
  else job = validateJobDescription(jobDescription)
  return { resume, job }
}
