"""Notice Reader endpoint (docs/design/notice_reader.md).

Read-only: it creates no run, writes nothing to the database and never touches the knowledge index. The result only
pre-fills the report form; the submitted signal still goes through POST /cases and Signal Intake.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from models.api_models import ErrorResponse
from models.domain import User
from routers.errors import ApiError
from routers.security import SUBMITTERS, require_roles
from services.notice_reader import MAX_PDF_BYTES, NoticeError

router = APIRouter(prefix="/notices", tags=["Notice Reader"])
ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 422: {"model": ErrorResponse},
          502: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


@router.post("/read", responses=ERRORS,
             summary="Read a supplier's notice (text PDF, .txt or pasted text) and return verified form values "
                     "with their source quotes (read-only; creates nothing)")
def read_notice(request: Request, file: UploadFile | None = File(default=None), text: str | None = Form(default=None),
                _: User = Depends(require_roles(SUBMITTERS))) -> dict:
    reader = request.app.state.notice_reader
    try:
        if file is not None and file.filename:
            data = file.file.read(MAX_PDF_BYTES + 1)
            kind, raw = reader.text_from_upload(filename=file.filename, content_type=file.content_type or "", data=data)
            return reader.read(raw, source_kind=kind, source_name=file.filename)
        if text and text.strip():
            return reader.read(text, source_kind="pasted", source_name=None)
        raise NoticeError("Add a PDF or .txt file, or paste the notice text.", code="notice_missing")
    except NoticeError as exc:
        headers = {"Retry-After": str(int(exc.retry_after_s) + 1)} if exc.retry_after_s else None
        raise ApiError(exc.status, exc.code, str(exc), headers=headers) from None
