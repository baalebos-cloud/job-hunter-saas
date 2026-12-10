"""Team console: Legal matters (see services/legal_matters.py).

Reading needs ``matters:read``; changes need ``matters:manage``; legal holds and
deleting a closed matter need ``matters:admin``. Every action is written to the
audit log (reference, type and file name only).
"""
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.roles import has_permission, require_console
from backend.app.models.legal_matter import LegalMatter, LegalMatterFile
from backend.app.services import legal_matters as svc
from backend.app.services.audit import record_event
from backend.app.services.resume_storage import StorageIntegrityError

router = APIRouter(tags=['Legal matters'])
read = require_console('matters:read')
manage = require_console('matters:manage')
admin = require_console('matters:admin')


class MatterIn(BaseModel):
    kind: str = Field(..., max_length=24)
    title: str = Field(..., max_length=200)
    counterparty: str | None = Field(None, max_length=200)
    priority: str = Field('normal', max_length=10)
    due_on: date | None = None
    assignee_id: int | None = None
    note: str | None = Field(None, max_length=4000)


class MatterPatch(BaseModel):
    status: str | None = Field(None, max_length=20)
    priority: str | None = Field(None, max_length=10)
    assignee_id: int | None = None
    due_on: date | None = None
    title: str | None = Field(None, max_length=200)
    counterparty: str | None = Field(None, max_length=200)


class TextIn(BaseModel):
    text: str = Field(..., max_length=4000)


class HoldIn(BaseModel):
    on: bool
    reason: str = Field(..., max_length=1000)


def _run(fn):
    try:
        return fn()
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except svc.WorkflowError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


def _matter(db: Session, matter_id: int) -> LegalMatter:
    matter = db.get(LegalMatter, matter_id)
    if not matter:
        raise HTTPException(404, 'Matter not found.')
    return matter


def _audit(request: Request, user, action: str, matter_ref: str, kind: str, **extra):
    record_event(f'legal.matter_{action}', actor=user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'ref': matter_ref, 'kind': kind, **extra})


def _detail(db: Session, user, matter: LegalMatter) -> dict:
    return {**svc.detail(db, matter), 'can_manage': has_permission(db, user, 'matters:manage'),
            'can_admin': has_permission(db, user, 'matters:admin')}


@router.get('')
def queue(db: Session = Depends(get_db), user=Depends(read)):
    return {**svc.list_matters(db), 'me': user.id, 'can_manage': has_permission(db, user, 'matters:manage'),
            'can_admin': has_permission(db, user, 'matters:admin')}


@router.post('', status_code=201)
def open_matter(body: MatterIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    matter = _run(lambda: svc.create(db, user, body.kind, body.title, body.counterparty, body.priority,
                                     body.due_on, body.assignee_id, body.note))
    _audit(request, user, 'opened', svc.ref(matter), matter.kind)
    return _detail(db, user, matter)


@router.get('/{matter_id}')
def matter_detail(matter_id: int, db: Session = Depends(get_db), user=Depends(read)):
    return _detail(db, user, _matter(db, matter_id))


@router.patch('/{matter_id}')
def update_matter(matter_id: int, body: MatterPatch, request: Request, db: Session = Depends(get_db),
                  user=Depends(manage)):
    matter = _matter(db, matter_id)
    changes = body.model_dump(exclude_unset=True)
    for key in ('status', 'priority', 'title'):
        if key in changes and changes[key] is None:
            changes.pop(key)
    done = _run(lambda: svc.update(db, user, matter, changes))
    if done:
        _audit(request, user, 'updated', svc.ref(matter), matter.kind, fields=sorted(changes))
    return _detail(db, user, matter)


@router.post('/{matter_id}/notes')
def add_note(matter_id: int, body: TextIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    matter = _matter(db, matter_id)
    _run(lambda: svc.add_note(db, user, matter, body.text))
    _audit(request, user, 'note_added', svc.ref(matter), matter.kind)
    return _detail(db, user, matter)


@router.post('/{matter_id}/close')
def close_matter(matter_id: int, body: TextIn, request: Request, db: Session = Depends(get_db),
                 user=Depends(manage)):
    matter = _matter(db, matter_id)
    _run(lambda: svc.close(db, user, matter, body.text))
    _audit(request, user, 'closed', svc.ref(matter), matter.kind)
    return _detail(db, user, matter)


@router.post('/{matter_id}/reopen')
def reopen_matter(matter_id: int, body: TextIn, request: Request, db: Session = Depends(get_db),
                  user=Depends(manage)):
    matter = _matter(db, matter_id)
    _run(lambda: svc.reopen(db, user, matter, body.text))
    _audit(request, user, 'reopened', svc.ref(matter), matter.kind)
    return _detail(db, user, matter)


@router.post('/{matter_id}/hold')
def legal_hold(matter_id: int, body: HoldIn, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    matter = _matter(db, matter_id)
    _run(lambda: svc.set_hold(db, user, matter, body.on, body.reason))
    _audit(request, user, 'hold_placed' if body.on else 'hold_lifted', svc.ref(matter), matter.kind)
    return _detail(db, user, matter)


@router.delete('/{matter_id}')
def delete_matter(matter_id: int, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    matter = _matter(db, matter_id)
    matter_ref, kind = svc.ref(matter), matter.kind
    history = svc.lifecycle(db, matter)          # keeps the monthly summary's past totals after deletion
    files = _run(lambda: svc.delete(db, matter))
    _audit(request, user, 'deleted', matter_ref, kind, files_deleted=files, lifecycle=history)
    return {'deleted': matter_ref}


@router.post('/{matter_id}/files', status_code=201)
async def upload_file(matter_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                      user=Depends(manage)):
    matter = _matter(db, matter_id)
    raw = await file.read(svc.MAX_FILE_BYTES + 1)
    record = _run(lambda: svc.add_file(db, user, matter, file.filename, raw))
    _audit(request, user, 'file_added', svc.ref(matter), matter.kind, file=record.filename, size=record.size_bytes)
    return _detail(db, user, matter)


@router.get('/{matter_id}/files/{file_id}')
def download_file(matter_id: int, file_id: int, request: Request, db: Session = Depends(get_db),
                  user=Depends(read)):
    matter = _matter(db, matter_id)
    record = db.get(LegalMatterFile, file_id)
    if not record or record.matter_id != matter.id:
        raise HTTPException(404, 'File not found.')
    try:
        body = svc.read_file(db, user, matter, record)
    except StorageIntegrityError as exc:
        raise HTTPException(500, str(exc))
    _audit(request, user, 'file_downloaded', svc.ref(matter), matter.kind, file=record.filename)
    return Response(body, media_type=record.content_type, headers={
        'Content-Disposition': f"attachment; filename*=UTF-8''{quote(record.filename)}",
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
