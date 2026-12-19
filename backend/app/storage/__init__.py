"""Immutable originals. SQL bytes participate in the caller's transaction."""
from hashlib import sha256
from pathlib import Path
import re

from ..config import settings
from ..models import DocumentFile


class Unavailable(Exception):
    pass


class IntegrityFailure(Exception):
    pass


def digest(data):
    return sha256(data).hexdigest()


def verify(data, size, checksum):
    if not data or len(data) != size or digest(data) != checksum:
        raise IntegrityFailure
    return data


class Postgres:
    def __init__(self, db, doc):
        self.db, self.doc = db, doc

    def read(self):
        from sqlalchemy import func
        row = self.db.query(DocumentFile.content).filter_by(
            kb_id=self.doc.kb_id, doc_id=self.doc.id).filter(
                func.length(DocumentFile.content) <= settings.max_upload_mb * 1024**2).first()
        return row.content if row else None

    def put(self, data):
        self.db.add(DocumentFile(doc_id=self.doc.id, kb_id=self.doc.kb_id, content=data))
        self.db.flush()
        verify(self.read(), len(data), digest(data))
        return digest(data)


class Local:
    @staticmethod
    def path(key):
        root = (Path(settings.upload_dir) / "objects").resolve()
        path = (root / key).resolve()
        if not path.is_relative_to(root):
            raise IntegrityFailure
        return path

    def create(self, key, data, mime):
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as stream:
                stream.write(data)
        except FileExistsError:
            pass
        return digest(data)

    def read(self, key, etag, limit):
        with self.path(key).open("rb") as stream:
            data = stream.read(limit+1)
        if digest(data) != etag:
            raise IntegrityFailure
        return data

    def remove(self, key):
        self.path(key).unlink(missing_ok=True)


class Objects:
    def __init__(self, driver):
        self.driver = driver

    def _run(self, method, key, *args):
        if not re.fullmatch(r"(?:[a-f0-9]{32}/){3}[a-f0-9]{32}", key):
            raise IntegrityFailure
        try:
            return method(key, *args)
        except IntegrityFailure:
            raise
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if status in (404, 408, 429) or (status and status >= 500):
                raise Unavailable from None
            if isinstance(exc, (FileNotFoundError, TimeoutError, ConnectionError)):
                raise Unavailable from None
            if isinstance(exc, getattr(self.driver, "transport_errors", ())):
                raise Unavailable from None
            # Never fall back on denied access, precondition failures or unknown errors.
            raise IntegrityFailure from None

    def put(self, key, data, mime):
        if not 0 < len(data) <= settings.max_upload_mb * 1024**2:
            raise IntegrityFailure
        etag = self._run(self.driver.create, key, data, mime)
        verify(self.get(key, etag), len(data), digest(data))
        return etag

    def get(self, key, etag):
        return self._run(self.driver.read, key, etag, settings.max_upload_mb * 1024**2)

    def delete(self, key):
        self._run(self.driver.remove, key)


def adapter(location):
    if location == "local":
        return Objects(Local())
    if location == "azure":
        from .azure import Azure
        return Objects(Azure())
    raise IntegrityFailure
