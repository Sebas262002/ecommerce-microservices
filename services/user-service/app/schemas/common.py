from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PageResponse(BaseModel, Generic[T]):
    """
    Respuesta paginada genérica (equivale a Page<T> de Spring Data).
    Sirve para cualquier lista: PageResponse[UserResponse], PageResponse[ProductResponse]...
    """

    items: list[T]   # los elementos de ESTA página
    total: int       # cuántos hay en total (en todas las páginas)
    page: int        # página actual (empieza en 1)
    size: int        # cuántos por página
    pages: int       # cuántas páginas hay en total
