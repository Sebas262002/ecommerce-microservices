import uuid
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import InsufficientFundsError, PaymentConflictError, PaymentNotFoundError
from app.models.transaction import COBRO, REEMBOLSO, Transaction
from app.repositories.transaction_repository import TransactionRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.payment import PaymentResponse, PaymentStatusResponse
from app.services.wallet_service import WalletService


class PaymentService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.wallets = WalletRepository(db)
        self.transactions = TransactionRepository(db)


    def charge(
        self, order_id: uuid.UUID, user_id: uuid.UUID, amount: Decimal
    ) -> tuple[PaymentResponse, bool]:
        """Devuelve (cobro, cobrado_ahora). cobrado_ahora=False si ya estaba cobrado (reintento)."""
        existing = self.transactions.get_by_order(order_id, COBRO)
        if existing is not None:
            return self._same_charge_or_conflict(existing, user_id, amount), False

        wallet, _ = WalletService(self.db).ensure_wallet(user_id)

        new_balance = self.wallets.subtract_if_enough(wallet.id, amount)
        if new_balance is None:
            self.db.rollback()
            self.db.refresh(wallet)
            raise InsufficientFundsError(
                f"Saldo insuficiente: tienes {wallet.balance} y el pedido cuesta {amount}"
            )

        try:
            tx = self.transactions.add(
                Transaction(
                    wallet_id=wallet.id,
                    type=COBRO,
                    amount=amount,
                    balance_after=new_balance,
                    order_id=order_id,
                )
            )
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self.transactions.get_by_order(order_id, COBRO)
            return self._same_charge_or_conflict(existing, user_id, amount), False

        return self._to_response(tx, user_id), True


    def refund(self, order_id: uuid.UUID) -> tuple[PaymentResponse, bool]:
        """Devuelve (reembolso, reembolsado_ahora). Idempotente igual que el cobro."""
        charge = self.transactions.get_by_order(order_id, COBRO)
        if charge is None:
            raise PaymentNotFoundError()

        wallet = self.wallets.get_by_id(charge.wallet_id)

        existing = self.transactions.get_by_order(order_id, REEMBOLSO)
        if existing is not None:
            return self._to_response(existing, wallet.user_id), False

        new_balance = self.wallets.add_balance(wallet.id, charge.amount)
        try:
            tx = self.transactions.add(
                Transaction(
                    wallet_id=wallet.id,
                    type=REEMBOLSO,
                    amount=charge.amount,
                    balance_after=new_balance,
                    order_id=order_id,
                )
            )
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self.transactions.get_by_order(order_id, REEMBOLSO)
            return self._to_response(existing, wallet.user_id), False

        return self._to_response(tx, wallet.user_id), True

    # ---------- Consultar estado ----------

    def status(self, order_id: uuid.UUID) -> PaymentStatusResponse:
        charge = self.transactions.get_by_order(order_id, COBRO)
        refund = self.transactions.get_by_order(order_id, REEMBOLSO)
        return PaymentStatusResponse(
            order_id=order_id,
            charged=charge is not None,
            refunded=refund is not None,
            amount=charge.amount if charge else None,
        )

    # ---------- Ayudantes ----------

    def _same_charge_or_conflict(
        self, existing: Transaction, user_id: uuid.UUID, amount: Decimal
    ) -> PaymentResponse:
        wallet = self.wallets.get_by_id(existing.wallet_id)
        if wallet.user_id != user_id or existing.amount != amount:
            raise PaymentConflictError()
        return self._to_response(existing, user_id)

    @staticmethod
    def _to_response(tx: Transaction, user_id: uuid.UUID) -> PaymentResponse:
        return PaymentResponse(
            order_id=tx.order_id,
            user_id=user_id,
            transaction_id=tx.id,
            type=tx.type,
            amount=tx.amount,
            balance_after=tx.balance_after,
            created_at=tx.created_at,
        )
