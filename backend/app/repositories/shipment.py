"""Repositories cho ShipmentReturns / ShipmentReturnItems (hàng của đơn hủy khi đang giao, chờ quay về kho)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models import Order, ShipmentReturn, ShipmentReturnItem

from .base import BaseRepository
from .order_scope import order_is_responsible_to


class ShipmentReturnRepository(BaseRepository[ShipmentReturn]):
    model = ShipmentReturn

    def get_by_order(self, order_id: uuid.UUID) -> ShipmentReturn | None:
        return self.session.scalars(
            select(ShipmentReturn).where(ShipmentReturn.OrderId == order_id).options(selectinload(ShipmentReturn.items))
        ).one_or_none()

    def get_by_order_for_update(self, order_id: uuid.UUID) -> ShipmentReturn | None:
        """Khóa hồ sơ của đơn (FOR UPDATE) trước khi ghi nhận nhận hàng."""
        rows = self._scalars_for_update(
            select(ShipmentReturn).where(ShipmentReturn.OrderId == order_id).with_for_update()
        )
        return rows[0] if rows else None

    def list_returns(
        self, *, status: str | None = None, assigned_staff_id: uuid.UUID | None = None,
        offset: int | None = None, limit: int | None = None
    ) -> list[ShipmentReturn]:
        conditions = [] if status is None else [ShipmentReturn.Status == status]
        stmt = select(ShipmentReturn).join(Order, Order.OrderId == ShipmentReturn.OrderId).where(*conditions)
        if assigned_staff_id is not None:
            stmt = stmt.where(order_is_responsible_to(assigned_staff_id))
        stmt = stmt.order_by(ShipmentReturn.CreatedAt, ShipmentReturn.ShipmentReturnId)
        if offset is not None:
            stmt = stmt.offset(offset)
        if limit is not None:
            stmt = stmt.limit(limit)
        stmt = stmt.options(selectinload(ShipmentReturn.items))
        return list(self.session.scalars(stmt).all())

    def count_returns(self, *, status: str | None = None, assigned_staff_id: uuid.UUID | None = None) -> int:
        conditions = [] if status is None else [ShipmentReturn.Status == status]
        stmt = select(func.count(ShipmentReturn.ShipmentReturnId)).select_from(ShipmentReturn).join(
            Order, Order.OrderId == ShipmentReturn.OrderId
        ).where(*conditions)
        if assigned_staff_id is not None:
            stmt = stmt.where(order_is_responsible_to(assigned_staff_id))
        return int(self.session.scalar(stmt) or 0)


class ShipmentReturnItemRepository(BaseRepository[ShipmentReturnItem]):
    model = ShipmentReturnItem

    def list_by_return(self, shipment_return_id: uuid.UUID) -> list[ShipmentReturnItem]:
        return self.get_all(
            ShipmentReturnItem.ShipmentReturnId == shipment_return_id,
            order_by=(ShipmentReturnItem.OrderItemId, ShipmentReturnItem.ShipmentReturnItemId),
        )
