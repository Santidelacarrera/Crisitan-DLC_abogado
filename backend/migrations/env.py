from alembic import context

from app.core.config import settings
from sqlalchemy import create_engine

from app.core.db import Base
from app.modules.assistant import models as _assistant  # noqa: F401
from app.modules.audit import models as _audit  # noqa: F401
from app.modules.calendar import models as _calendar  # noqa: F401
from app.modules.cases import models as _cases  # noqa: F401
from app.modules.clients import models as _clients  # noqa: F401
from app.modules.documents import models as _documents  # noqa: F401
from app.modules.judicial import models as _judicial  # noqa: F401
from app.modules.identity import models as _identity  # noqa: F401
from app.modules.whatsapp import models as _whatsapp  # noqa: F401

target_metadata = Base.metadata


def run() -> None:
    if context.is_offline_mode():
        context.configure(url=settings.database_url, target_metadata=target_metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(settings.migration_database_url or settings.database_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


run()
