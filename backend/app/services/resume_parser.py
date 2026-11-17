"""Text extraction from uploaded documents: resumes (PDF, DOCX) and job
descriptions (PDF, DOCX, TXT). Both go through the same validation, temporary
directory handling and extractors; only the allowed extensions differ.

Security notes
--------------
* Files are validated by extension, size and *magic bytes* (file signature),
  so a renamed executable is rejected even with a ".pdf" extension. Plain
  text has no signature, so a ``.txt`` file containing NUL bytes (a binary
  file) is rejected instead.
* Document contents are only read as text; nothing inside them is executed
  (no macros, no embedded scripts, no external links are followed).
* Uploads are written to a private temporary directory (mode 0700) under a
  generated filename, never the user-supplied one, and the directory is
  removed in a ``finally`` block whether parsing succeeds or fails.
* Scanned (image-only) PDFs are NOT supported: OCR is not implemented, and
  such files are reported as having no extractable text.
"""

import os
import shutil
import tempfile
import zipfile
from pathlib import Path

from app.config import settings

PDF_SIGNATURE = b"%PDF-"
ZIP_SIGNATURE = b"PK\x03\x04"  # DOCX files are ZIP archives


class ResumeParseError(Exception):
    """Base class for user-facing parsing errors."""

    status_code = 422


class UnsupportedFileError(ResumeParseError):
    status_code = 415


class FileTooLargeError(ResumeParseError):
    status_code = 413


class EmptyDocumentError(ResumeParseError):
    status_code = 422


class CorruptedDocumentError(ResumeParseError):
    status_code = 422


TEMP_DIR_PREFIX = "resume_matcher_"


def get_extension(filename: str) -> str:
    return Path(filename or "").suffix.lower()


def _join_types(extensions) -> str:
    """('.pdf', '.docx', '.txt') -> 'PDF, DOCX or TXT'."""
    names = [e.lstrip(".").upper() for e in extensions]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


def validate_upload(
    filename: str,
    content: bytes,
    allowed_extensions: tuple | None = None,
    label: str = "resume",
) -> str:
    """Validate an upload and return its normalized extension.

    ``allowed_extensions`` defaults to the resume types; ``label`` names the
    document in user-facing messages ("resume", "job description").
    """
    allowed_extensions = allowed_extensions or settings.allowed_extensions
    ext = get_extension(filename)
    if ext not in allowed_extensions:
        raise UnsupportedFileError(
            f"Unsupported file type '{ext or 'unknown'}'. Please upload a "
            f"{_join_types(allowed_extensions)} file or paste your {label} text."
        )
    if len(content) == 0:
        raise EmptyDocumentError("The uploaded file is empty.")
    if len(content) > settings.max_file_size_bytes:
        limit_mb = settings.max_file_size_bytes // (1024 * 1024)
        raise FileTooLargeError(f"The file is larger than the {limit_mb} MB limit.")
    if ext == ".pdf" and not content.startswith(PDF_SIGNATURE):
        raise CorruptedDocumentError(
            "This file does not look like a valid PDF (missing PDF signature)."
        )
    if ext == ".docx" and not content.startswith(ZIP_SIGNATURE):
        raise CorruptedDocumentError(
            "This file does not look like a valid DOCX document. Note that old "
            f"Word .doc files are not supported; save the {label} as .docx or PDF."
        )
    if ext == ".txt" and b"\x00" in content:
        raise CorruptedDocumentError(
            "This file does not look like a plain-text document. Please save it as "
            "UTF-8 text, or upload a PDF or DOCX."
        )
    return ext


def _import_pymupdf():
    try:
        import pymupdf
    except ImportError:  # PyMuPDF releases before 1.24.3 only provide "fitz"
        import fitz as pymupdf
    return pymupdf


def _extract_pdf(path: Path) -> str:
    pymupdf = _import_pymupdf()

    try:
        # Open from bytes, not the path: if opening fails, PyMuPDF's exception
        # keeps a path-opened file handle alive, and Windows then refuses to
        # delete the temporary file.
        doc = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
    except Exception as exc:  # PyMuPDF raises several internal error types
        raise CorruptedDocumentError(
            "The PDF could not be opened. It may be corrupted or incomplete."
        ) from exc
    try:
        if doc.needs_pass:
            raise CorruptedDocumentError(
                "The PDF is password-protected. Please upload an unlocked copy."
            )
        if doc.page_count == 0:
            raise EmptyDocumentError("The PDF has no pages.")
        try:
            pages = [page.get_text("text") for page in doc]
        except Exception as exc:
            raise CorruptedDocumentError("Text could not be read from this PDF.") from exc
    finally:
        doc.close()
    text = "\n".join(pages).strip()
    if not text:
        raise EmptyDocumentError(
            "No extractable text was found in this PDF. It may be a scanned image; "
            "OCR is not supported, so please upload a text-based PDF/DOCX or paste the text."
        )
    return text


def _extract_docx(path: Path) -> str:
    import docx  # python-docx

    try:
        document = docx.Document(str(path))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise CorruptedDocumentError(
            "The DOCX file could not be opened. It may be corrupted."
        ) from exc
    except Exception as exc:
        raise CorruptedDocumentError("The DOCX file could not be read.") from exc

    parts = [p.text for p in document.paragraphs]
    # Many resume templates put content in tables (e.g. two-column layouts).
    for table in document.tables:
        for row in table.rows:
            seen = set()
            for cell in row.cells:
                # Merged cells are returned repeatedly; keep each once.
                if id(cell._tc) in seen:
                    continue
                seen.add(id(cell._tc))
                parts.append(cell.text)
    text = "\n".join(p for p in parts if p and p.strip()).strip()
    if not text:
        raise EmptyDocumentError("No text was found in this DOCX document.")
    return text


def _extract_txt(path: Path) -> str:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")  # also strips a UTF-8 byte-order mark
    except UnicodeDecodeError:
        # Legacy encodings (e.g. Windows-1252 exports): latin-1 maps every byte,
        # so decoding never fails; at worst a few punctuation marks look odd.
        text = data.decode("latin-1")
    text = text.strip()
    if not text:
        raise EmptyDocumentError("No text was found in this text file.")
    return text


_EXTRACTORS = {".pdf": _extract_pdf, ".docx": _extract_docx, ".txt": _extract_txt}


def extract_document_text(
    filename: str,
    content: bytes,
    allowed_extensions: tuple | None = None,
    label: str = "resume",
) -> str:
    """Validate and extract text from an uploaded document.

    The bytes are written to a private temporary directory that is always
    deleted afterwards.
    """
    ext = validate_upload(filename, content, allowed_extensions, label)
    tmp_dir = tempfile.mkdtemp(prefix=TEMP_DIR_PREFIX)
    try:
        os.chmod(tmp_dir, 0o700)
        tmp_path = Path(tmp_dir) / f"upload{ext}"  # never trust the client's filename
        tmp_path.write_bytes(content)
        return _EXTRACTORS[ext](tmp_path)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def extract_text_from_file(filename: str, content: bytes) -> str:
    """Validate and extract text from an uploaded resume file (PDF or DOCX)."""
    return extract_document_text(filename, content, settings.allowed_extensions, "resume")


def extract_job_description_text(filename: str, content: bytes) -> str:
    """Validate and extract text from an uploaded job description (PDF, DOCX or TXT)."""
    return extract_document_text(
        filename, content, settings.jd_allowed_extensions, "job description"
    )
