from uuid import UUID

from pydantic import BaseModel, ConfigDict


class QuelleListItem(BaseModel):
    """Kompaktes Schema für Dropdown/Filter — nur was die Liste braucht."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    typ: str