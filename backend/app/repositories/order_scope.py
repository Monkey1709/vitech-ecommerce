"""Shared SQL predicates for the staff member responsible for an order."""

from sqlalchemy import and_, case, func, select

from app.models import Order, OrderStatusHistory, User


def order_responsible_staff_id():
    """Resolve ownership from the first confirmation or an explicit pending assignment.

    A Staff assignment made while Pending remains authoritative when an Admin confirms
    on that staff member's behalf. The first confirmation remains authoritative for
    legacy rows where an Admin takeover may have overwritten Orders.AssignedStaffId.
    """
    first_confirmer = (
        select(OrderStatusHistory.ChangedByUserId)
        .where(
            OrderStatusHistory.OrderId == Order.OrderId,
            OrderStatusHistory.OldStatus == "Pending",
            OrderStatusHistory.NewStatus == "Confirmed",
            OrderStatusHistory.ChangedByUserId.is_not(None),
        )
        .order_by(OrderStatusHistory.ChangedAt, OrderStatusHistory.OrderStatusHistoryId)
        .limit(1)
        .correlate(Order)
        .scalar_subquery()
    )
    first_confirmer_role = (
        select(User.Role)
        .where(User.UserId == first_confirmer)
        .correlate(Order)
        .scalar_subquery()
    )
    assigned_staff_role = (
        select(User.Role)
        .where(User.UserId == Order.AssignedStaffId)
        .correlate(Order)
        .scalar_subquery()
    )
    # An explicit Admin assignment made while Pending stays authoritative even if
    # an Admin performs the first status transition on the assignee's behalf.
    return case(
        (
            and_(first_confirmer_role == "Admin", assigned_staff_role == "Staff"),
            Order.AssignedStaffId,
        ),
        else_=func.coalesce(first_confirmer, Order.AssignedStaffId),
    )


def order_is_responsible_to(user_id):
    return order_responsible_staff_id() == user_id


def order_has_no_responsible_staff():
    return order_responsible_staff_id().is_(None)
