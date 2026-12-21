"""SQLAlchemy declarative base.

Models are hand-mapped to the SQL migrations (the schema source of truth).
Never create tables from these models and never autogenerate migrations.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    metadata = MetaData(schema="kafium")
