"""Ungenutzte Vektor-Spalte und IVFFlat-Indizes entfernen (E-21)

`organisations.kurzbeschreibung_embedding` wurde nie geschrieben oder gelesen. Die beiden IVFFlat-Indizes
nutzt seit dem Ausbau der Förder-Strategie (2026-11-18) kein Aufrufer mehr: Matching und Dublettenprüfung
rechnen die Cosine exakt in Python.

Revision ID: 1b2c3d4e5f6a
Revises: 0a1b2c3d4e5f
Create Date: 2026-11-18
"""
from typing import Sequence, Union

from alembic import op
import pgvector.sqlalchemy
import sqlalchemy as sa

revision: str = "1b2c3d4e5f6a"
down_revision: Union[str, Sequence[str], None] = "0a1b2c3d4e5f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_organisations_embedding_ivfflat", table_name="organisations")
    op.drop_index("ix_foerderprogramme_embedding_ivfflat", table_name="foerderprogramme")
    op.drop_column("organisations", "kurzbeschreibung_embedding")


def downgrade() -> None:
    op.add_column(
        "organisations",
        sa.Column("kurzbeschreibung_embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
    )
    op.create_index(
        "ix_foerderprogramme_embedding_ivfflat", "foerderprogramme", ["beschreibung_embedding"],
        unique=False, postgresql_using="ivfflat",
        postgresql_ops={"beschreibung_embedding": "vector_cosine_ops"}, postgresql_with={"lists": "16"},
    )
    op.create_index(
        "ix_organisations_embedding_ivfflat", "organisations", ["kurzbeschreibung_embedding"],
        unique=False, postgresql_using="ivfflat",
        postgresql_ops={"kurzbeschreibung_embedding": "vector_cosine_ops"}, postgresql_with={"lists": "16"},
    )
