import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.cart import Cart


class CartRepository:
    """Acceso a datos de 'carts' y 'cart_items' (equivale a un JpaRepository). No hace commit."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_user(self, user_id: uuid.UUID) -> Cart | None:
        return self.db.scalar(select(Cart).where(Cart.user_id == user_id))

    def get_by_user_for_update(self, user_id: uuid.UUID) -> Cart | None:
        """
        Lee el carrito y lo BLOQUEA hasta el commit: WITH (UPDLOCK, ROWLOCK).
        Si llega otra compra del mismo usuario al mismo tiempo, espera a que esta termine.

        Ojo: en SQL Server, .with_for_update() de SQLAlchemy NO genera ningún bloqueo,
        por eso usamos el "hint" propio de SQL Server con .with_hint().
        """
        stmt = (
            select(Cart)
            .with_hint(Cart, "WITH (UPDLOCK, ROWLOCK)", "mssql")
            .where(Cart.user_id == user_id)
        )
        return self.db.scalar(stmt)

    def create(self, user_id: uuid.UUID) -> Cart:
        cart = Cart(user_id=user_id)
        self.db.add(cart)
        self.db.flush()
        self.db.refresh(cart)
        return cart
