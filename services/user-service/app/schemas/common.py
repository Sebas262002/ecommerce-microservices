from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PageResponse(BaseModel, Generic[T]):
    """
    Respuesta paginada genérica (equivale a Page<T> de Spring Data).
    Sirve para cualquier lista: PageResponse[UserResponse], PageResponse[ProductResponse]...
    """

    items: list[T]
    total: int
    page: int
    size: int
    pages: int
