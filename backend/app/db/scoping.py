from typing import Any

from sqlalchemy import Select, select

from app.models import Base


class UnscopedModelError(TypeError):
    pass


def scoped_select[ModelType: Base](model: type[ModelType], user_id: str) -> Select[tuple[ModelType]]:
    user_id_column: Any = getattr(model, "user_id", None)
    if user_id_column is None:
        raise UnscopedModelError(f"{model.__name__} has no user_id column")
    if not user_id:
        raise ValueError("user_id is required for a scoped query")
    return select(model).where(user_id_column == user_id)
