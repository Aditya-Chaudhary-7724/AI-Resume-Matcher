import pytest

from app.services import resume_parser as rp
from tests.conftest import make_blank_pdf_bytes, make_docx_bytes, make_pdf_bytes

REQUIRED_KEYS = {
    "overall_match_score",
    "tfidf_similarity",
    "skill_coverage",
    "matched_skills",
    "missing_skills",
    "additional_skills",
    "extracted_resume_text_length",
    "job_description_keywords",
    "recommendations",
    "scoring_method",
}


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok" and body["skills_in_taxonomy"] > 50


def test_openapi_docs_available(client):
    assert client.get("/docs").status_code == 200
    assert "/api/analyze" in client.get("/openapi.json").json()["paths"]


def test_analyze_with_pasted_text(client, backend_resume_text, backend_jd):
    res = client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": backend_jd}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert REQUIRED_KEYS <= body.keys()
    assert body["input_source"] == {"type": "text"}
    assert 0 <= body["overall_match_score"] <= 100


def test_analyze_with_pdf(client, backend_resume_text, backend_jd):
    pdf = make_pdf_bytes(backend_resume_text)
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("resume.pdf", pdf, "application/pdf")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["input_source"]["filename"] == "resume.pdf"
    assert "Python" in {s["name"] for s in body["matched_skills"]}


def test_pdf_and_text_give_same_skills(client, backend_resume_text, backend_jd):
    pdf = make_pdf_bytes(backend_resume_text)
    from_pdf = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("r.pdf", pdf, "application/pdf")},
    ).json()
    from_text = client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": backend_jd}
    ).json()
    assert {s["name"] for s in from_pdf["matched_skills"]} == {
        s["name"] for s in from_text["matched_skills"]
    }


def test_analyze_with_docx(client, backend_jd):
    docx_bytes = make_docx_bytes(
        ["Backend developer", "Python, FastAPI, PostgreSQL, Docker, Git and AWS for REST APIs"]
    )
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("cv.docx", docx_bytes, "application/octet-stream")},
    )
    assert res.status_code == 200, res.text
    assert "AWS" in {s["name"] for s in res.json()["matched_skills"]}


def test_missing_resume_returns_400(client, backend_jd):
    res = client.post("/api/analyze", data={"job_description": backend_jd})
    assert res.status_code == 400
    assert "upload a resume" in res.json()["detail"]


def test_both_file_and_text_returns_400(client, backend_resume_text, backend_jd):
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd, "resume_text": backend_resume_text},
        files={"resume_file": ("r.pdf", make_pdf_bytes(backend_resume_text), "application/pdf")},
    )
    assert res.status_code == 400


def test_missing_job_description_returns_400(client, backend_resume_text):
    res = client.post("/api/analyze", data={"resume_text": backend_resume_text})
    assert res.status_code == 400
    assert "job description" in res.json()["detail"]


def test_short_job_description_returns_422(client, backend_resume_text):
    res = client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": "Python dev"}
    )
    assert res.status_code == 422
    assert "too short" in res.json()["detail"]


def test_unsupported_file_returns_415(client, backend_jd):
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("resume.txt", b"plain text resume", "text/plain")},
    )
    assert res.status_code == 415


def test_corrupted_pdf_returns_422(client, backend_jd):
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("resume.pdf", b"%PDF-1.7 corrupted", "application/pdf")},
    )
    assert res.status_code == 422
    assert "corrupted" in res.json()["detail"]


def test_scanned_pdf_returns_422(client, backend_jd):
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("scan.pdf", make_blank_pdf_bytes(), "application/pdf")},
    )
    assert res.status_code == 422
    assert "OCR" in res.json()["detail"]


def test_oversized_file_returns_413(client, backend_jd):
    big = b"%PDF-" + b"0" * (rp.settings.max_file_size_bytes + 10)
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("big.pdf", big, "application/pdf")},
    )
    assert res.status_code == 413


def test_resume_text_is_not_logged(client, caplog, backend_resume_text, backend_jd):
    caplog.set_level("DEBUG")
    client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": backend_jd}
    )
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "PRIYA" not in logged and "FastAPI and PostgreSQL" not in logged



NEW_KEYS = {
    "similarity_terms",
    "evidence_summary",
    "copied_text_removed",
    "score_cap",
    "documents",
}


def test_analyze_response_has_new_fields(client, backend_resume_text, backend_jd):
    body = client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": backend_jd}
    ).json()
    assert NEW_KEYS <= body.keys()
    assert body["score_cap"] is None
    assert body["documents"]["resume"]["spans"] and body["documents"]["job"]["spans"]
    assert {"evidence"} <= body["matched_skills"][0].keys()


def test_config_endpoint(client):
    res = client.get("/api/config")
    assert res.status_code == 200
    body = res.json()
    assert body["weights"] == {"tfidf": 0.6, "skill_coverage": 0.4}
    assert body["bands"] == [
        {"min": 60, "label": "Strong match"},
        {"min": 40, "label": "Good match"},
        {"min": 20, "label": "Partial match"},
        {"min": 0, "label": "Low match"},
    ]
    assert body["max_file_size_mb"] == 5
    assert body["min_resume_words"] == 10 and body["min_job_description_words"] == 10
    assert body["skills_in_taxonomy"] == 118
    assert sum(c["count"] for c in body["categories"]) == 118
    assert body["keyword_list_cap"] == 39.9
    assert "/api/config" in client.get("/openapi.json").json()["paths"]


def _request_limit():
    # Two uploads (resume and job description) plus form overhead.
    return 2 * rp.settings.max_file_size_bytes + rp.settings.request_overhead_bytes


def test_oversized_request_body_returns_413(client, backend_jd):
    big = b"%PDF-" + b"0" * (_request_limit() + 10)
    res = client.post(
        "/api/analyze",
        data={"job_description": backend_jd},
        files={"resume_file": ("big.pdf", big, "application/pdf")},
    )
    assert res.status_code == 413
    assert "too large" in res.json()["detail"]


def test_streamed_body_without_content_length_is_limited(client):
    chunk = b"0" * (256 * 1024)
    chunks = _request_limit() // len(chunk) + 2

    def body():
        yield (
            b'--xyz\r\nContent-Disposition: form-data; name="resume_file"; filename="r.pdf"\r\n'
            b"Content-Type: application/pdf\r\n\r\n%PDF-"
        )
        for _ in range(chunks):
            yield chunk

    res = client.post(
        "/api/analyze",
        content=body(),
        headers={"content-type": "multipart/form-data; boundary=xyz"},
    )
    assert res.status_code == 413
    assert "too large" in res.json()["detail"]


def test_uploads_are_spooled_in_memory_up_to_the_limit():
    from starlette.formparsers import MultiPartParser

    import app.main  # noqa: F401  (applies the setting)

    assert MultiPartParser.spool_max_size == rp.settings.max_file_size_bytes


# --- Job description uploads -------------------------------------------------


def _post_jd_file(client, resume_text, filename, content, mime="application/octet-stream"):
    return client.post(
        "/api/analyze",
        data={"resume_text": resume_text},
        files={"jd_file": (filename, content, mime)},
    )


def test_jd_text_still_works_and_reports_text_source(client, backend_resume_text, backend_jd):
    res = client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": backend_jd}
    )
    assert res.status_code == 200, res.text
    assert res.json()["job_description_source"] == {"type": "text"}


def test_jd_as_txt_matches_pasted_text(client, backend_resume_text, backend_jd):
    from_file = _post_jd_file(
        client, backend_resume_text, "job.txt", backend_jd.encode("utf-8"), "text/plain"
    )
    assert from_file.status_code == 200, from_file.text
    body = from_file.json()
    assert body["job_description_source"] == {
        "type": "file",
        "filename": "job.txt",
        "size_bytes": len(backend_jd.encode("utf-8")),
    }
    from_text = client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": backend_jd}
    ).json()
    # Same text, same pipeline: identical scores and skills.
    assert body["overall_match_score"] == from_text["overall_match_score"]
    assert {s["name"] for s in body["missing_skills"]} == {
        s["name"] for s in from_text["missing_skills"]
    }


def test_jd_as_pdf(client, backend_resume_text, backend_jd):
    res = _post_jd_file(
        client, backend_resume_text, "job.pdf", make_pdf_bytes(backend_jd), "application/pdf"
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["job_description_source"]["filename"] == "job.pdf"
    assert "Python" in {s["name"] for s in body["matched_skills"]}


def test_jd_as_docx(client, backend_resume_text, backend_jd):
    docx_bytes = make_docx_bytes(backend_jd.splitlines())
    res = _post_jd_file(client, backend_resume_text, "job.docx", docx_bytes)
    assert res.status_code == 200, res.text
    assert "Python" in {s["name"] for s in res.json()["matched_skills"]}


@pytest.mark.parametrize("kind", ["pdf", "docx", "txt"])
def test_resume_file_and_jd_file_only(client, backend_resume_text, backend_jd, kind):
    """A JD file alone is enough: no job_description field is sent at all."""
    jd_bytes = {
        "pdf": lambda: make_pdf_bytes(backend_jd),
        "docx": lambda: make_docx_bytes(backend_jd.splitlines()),
        "txt": lambda: backend_jd.encode(),
    }[kind]()
    res = client.post(
        "/api/analyze",
        files={
            "resume_file": ("r.pdf", make_pdf_bytes(backend_resume_text), "application/pdf"),
            "jd_file": (f"j.{kind}", jd_bytes, "application/octet-stream"),
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["input_source"]["filename"] == "r.pdf"
    assert body["job_description_source"]["filename"] == f"j.{kind}"
    assert "Python" in {s["name"] for s in body["matched_skills"]}


def test_resume_file_without_any_jd_returns_friendly_400(client, backend_resume_text):
    res = client.post(
        "/api/analyze",
        files={"resume_file": ("r.pdf", make_pdf_bytes(backend_resume_text), "application/pdf")},
    )
    assert res.status_code == 400
    assert res.json() == {
        "detail": "Please upload a job description file or paste the job description text."
    }


def test_openapi_job_description_is_not_required(client):
    schema = client.get("/openapi.json").json()
    body_ref = schema["paths"]["/api/analyze"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]["schema"]["$ref"]
    body = schema["components"]["schemas"][body_ref.rsplit("/", 1)[-1]]
    assert "job_description" not in body.get("required", [])


def test_jd_txt_in_legacy_encoding_is_decoded(client, backend_resume_text, backend_jd):
    content = ("Caf\u00e9 r\u00e9sum\u00e9 platform. " + backend_jd).encode("cp1252")
    res = _post_jd_file(client, backend_resume_text, "job.txt", content, "text/plain")
    assert res.status_code == 200, res.text


def test_jd_both_text_and_file_returns_400(client, backend_resume_text, backend_jd):
    res = client.post(
        "/api/analyze",
        data={"resume_text": backend_resume_text, "job_description": backend_jd},
        files={"jd_file": ("job.txt", backend_jd.encode(), "text/plain")},
    )
    assert res.status_code == 400
    assert "not both" in res.json()["detail"]


def test_jd_neither_text_nor_file_returns_400(client, backend_resume_text):
    res = client.post(
        "/api/analyze", data={"resume_text": backend_resume_text, "job_description": "  "}
    )
    assert res.status_code == 400
    assert "upload a job description file" in res.json()["detail"]


def test_jd_unsupported_extension_returns_415(client, backend_resume_text):
    res = _post_jd_file(client, backend_resume_text, "job.rtf", b"{\\rtf1 job}")
    assert res.status_code == 415
    detail = res.json()["detail"]
    assert detail.startswith("Job description file:")
    assert "PDF, DOCX or TXT" in detail


def test_jd_oversized_file_returns_413(client, backend_resume_text):
    big = b"a " * (rp.settings.max_file_size_bytes // 2 + 10)
    res = _post_jd_file(client, backend_resume_text, "job.txt", big, "text/plain")
    assert res.status_code == 413
    assert res.json()["detail"].startswith("Job description file:")


def test_jd_empty_file_returns_422(client, backend_resume_text):
    res = _post_jd_file(client, backend_resume_text, "job.txt", b"", "text/plain")
    assert res.status_code == 422
    assert "empty" in res.json()["detail"]


def test_jd_whitespace_only_txt_returns_422(client, backend_resume_text):
    res = _post_jd_file(client, backend_resume_text, "job.txt", b" \n\t \n", "text/plain")
    assert res.status_code == 422
    assert "No text was found" in res.json()["detail"]


def test_jd_scanned_pdf_returns_422(client, backend_resume_text):
    res = _post_jd_file(
        client, backend_resume_text, "scan.pdf", make_blank_pdf_bytes(), "application/pdf"
    )
    assert res.status_code == 422
    assert "OCR" in res.json()["detail"]


def test_jd_binary_txt_rejected(client, backend_resume_text):
    res = _post_jd_file(client, backend_resume_text, "job.txt", b"MZ\x90\x00\x03 binary")
    assert res.status_code == 422
    assert "plain-text" in res.json()["detail"]


def test_jd_file_too_short_uses_text_validation(client, backend_resume_text):
    res = _post_jd_file(client, backend_resume_text, "job.txt", b"Python developer", "text/plain")
    assert res.status_code == 422
    assert "too short" in res.json()["detail"]


def test_openapi_documents_jd_file(client):
    schema = client.get("/openapi.json").json()
    body_ref = schema["paths"]["/api/analyze"]["post"]["requestBody"]["content"][
        "multipart/form-data"
    ]["schema"]["$ref"]
    props = schema["components"]["schemas"][body_ref.rsplit("/", 1)[-1]]["properties"]
    assert {"jd_file", "job_description", "resume_file", "resume_text"} <= props.keys()
    assert "TXT" in props["jd_file"]["description"]
