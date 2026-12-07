"""Supresion definitiva de clientes, expedientes y documentos (Ley 21.719).

Borra las filas y los archivos cifrados; el registro de auditoria se conserva sin datos personales (solo ids y conteos)
porque es la prueba de que la supresion ocurrio. Los respaldos cifrados la reflejan cuando caducan (30 dias).
"""
import logging
from dataclasses import dataclass, field

from sqlalchemy import delete, select, update
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.modules.calendar.models import CalendarEvent, Notification, Task
from app.modules.cases.models import LegalCase
from app.modules.clients.models import Client
from app.modules.documents.models import Document, DocumentVersion
from app.modules.documents.storage import storage
from app.modules.judicial.models import JudicialMovement, JudicialQuery, JudicialSnapshot

log = logging.getLogger(__name__)


class EraseIn(BaseModel):
    # Se escribe el nombre de lo que se borra (nombre del cliente o de la causa, archivo del documento): un clic
    # equivocado no puede suprimir datos que no se recuperan.
    confirm: str = Field(min_length=1, max_length=300)


@dataclass
class Erased:
    cases: int = 0
    documents: int = 0
    events: int = 0
    tasks: int = 0
    storage_keys: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {"cases": self.cases, "documents": self.documents, "events": self.events, "tasks": self.tasks}


def _drop_notifications(db: Session, org_id: int, entity: str, ids: list[int]) -> None:
    # Los avisos copian el titulo del evento o el nombre de la causa en su texto.
    if ids:
        db.execute(delete(Notification).where(Notification.organization_id == org_id, Notification.entity == entity,
                                              Notification.entity_id.in_(ids)))


def erase_documents(db: Session, org_id: int, docs: list[Document], out: Erased) -> None:
    ids = [d.id for d in docs]
    if not ids:
        return
    out.storage_keys += [d.storage_key for d in docs]
    out.storage_keys += db.scalars(select(DocumentVersion.storage_key).where(DocumentVersion.document_id.in_(ids))).all()
    # Un evento sugerido desde el documento sigue siendo del expediente: pierde el vinculo, no se borra.
    db.execute(update(CalendarEvent).where(CalendarEvent.source_document_id.in_(ids)).values(source_document_id=None))
    _drop_notifications(db, org_id, "document", ids)
    # Extracciones, fragmentos (con sus embeddings) y versiones caen en cascada.
    db.execute(delete(Document).where(Document.id.in_(ids)))
    out.documents += len(ids)


def erase_case(db: Session, case: LegalCase, out: Erased) -> None:
    org_id = case.organization_id
    docs = db.scalars(select(Document).where(Document.case_id == case.id)).all()
    erase_documents(db, org_id, list(docs), out)
    db.execute(update(Document).where(Document.suggested_case_id == case.id).values(suggested_case_id=None))

    event_ids = db.scalars(select(CalendarEvent.id).where(CalendarEvent.case_id == case.id)).all()
    task_ids = db.scalars(select(Task.id).where(Task.case_id == case.id)).all()
    _drop_notifications(db, org_id, "event", list(event_ids))
    _drop_notifications(db, org_id, "task", list(task_ids))
    _drop_notifications(db, org_id, "case", [case.id])
    db.execute(delete(CalendarEvent).where(CalendarEvent.case_id == case.id))
    db.execute(delete(Task).where(Task.case_id == case.id))

    db.execute(delete(JudicialMovement).where(JudicialMovement.case_id == case.id))
    db.execute(delete(JudicialSnapshot).where(JudicialSnapshot.case_id == case.id))
    db.execute(delete(JudicialQuery).where(JudicialQuery.case_id == case.id))
    # Partes, movimientos, notas privadas, accesos y memoria del asistente caen en cascada.
    db.execute(delete(LegalCase).where(LegalCase.id == case.id))
    out.cases += 1
    out.events += len(event_ids)
    out.tasks += len(task_ids)


def erase_client(db: Session, client: Client, cases: list[LegalCase], out: Erased) -> None:
    for case in cases:
        erase_case(db, case, out)
    db.execute(delete(Client).where(Client.id == client.id))


def remove_files(keys: list[str]) -> None:
    # Despues del commit: si la base revierte, los archivos siguen ahi. Un archivo que no se pudo borrar queda cifrado y
    # sin referencia; se registra para borrarlo a mano.
    for key in keys:
        try:
            storage.delete(key)
        except OSError:
            log.error("no se pudo borrar el archivo %s tras una supresion", key)


def matches_confirmation(expected: str, given: str) -> bool:
    return " ".join(expected.split()).casefold() == " ".join(given.split()).casefold()
