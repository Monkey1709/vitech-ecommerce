"""Claiming orders and record visibility through HTTP with isolated SQLAlchemy storage."""
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Notification, Order, OrderStatusHistory, User
from app.repositories.order import OrderRepository
from app.repositories.user import NotificationRepository
from app.routers import orders, users
from app.routers.dependencies import get_notification_service, get_order_service
from app.services.order import OrderService
from app.services.user import NotificationService
from tests.test_admin_order_search import seed_orders
from tests.test_content_atomic import content  # noqa: F401


@pytest.fixture
def order_claim(content):
    first, second, cancelled = seed_orders(content)
    other = content['factory'].user('Staff')
    admin = content['actor']['value']
    staff = content['factory'].actor(content['staff'])
    with Session(content['engine']) as session:
        session.add(User(**{column.key: getattr(other, column.key) for column in User.__table__.columns}))
        session.get(Order, cancelled.OrderId).OrderStatus = 'Cancelled'
        for actor in (admin, staff, content['factory'].actor(other)):
            for order in (first, second):
                session.add(Notification(UserId=actor.user_id, Title='Đơn mới', Content='Bấm xử lý để nhận đơn',
                    NotificationType='NewOrder', ReferenceType='Order', ReferenceId=order.OrderId,
                    ActionUrl=f'/admin/orders/{order.OrderId}'))
        session.commit()
    content['client'].app.include_router(orders.admin_router)
    content['client'].app.include_router(users.router)

    def service():
        with Session(content['engine']) as session:
            yield OrderService(session)

    content['client'].app.dependency_overrides[get_order_service] = service
    def notifications():
        with Session(content['engine']) as session:
            yield NotificationService(session)
    content['client'].app.dependency_overrides[get_notification_service] = notifications
    return dict(**content, orders=(first, second, cancelled), actors=(admin, staff, content['factory'].actor(other)))


def order_ids(context, actor, **params):
    context['actor']['value'] = actor
    response = context['client'].get('/admin/orders', params=params)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['Total'] == len(data['Items'])
    return {row['OrderId'] for row in data['Items']}


@pytest.mark.parametrize('winner_index', [0, 1, 2])
def test_first_claim_wins_staff_only_see_own_orders_and_admin_sees_all(order_claim, winner_index):
    context = order_claim
    client = context['client']
    admin, staff, other = context['actors']
    winner = context['actors'][winner_index]
    first, second, _ = context['orders']
    path = f'/admin/orders/{first.OrderId}'
    assert order_ids(context, staff) == set()
    assert order_ids(context, other) == set()
    assert len(order_ids(context, admin)) == 3
    context['actor']['value'] = staff
    assert client.get(path).status_code == 404
    context['actor']['value'] = winner
    # A claim must lock and refresh the order row before checking its current owner.
    original = OrderRepository.get_by_id_for_update
    with patch.object(OrderRepository, 'get_by_id_for_update', autospec=True, side_effect=original) as locked:
        result = client.post(path + '/claim')
        assert result.status_code == 200, result.text
        assert locked.call_count == 1
    assert result.json()['AssignedStaffId'] == str(winner.user_id)
    assert result.json()['OrderStatus'] == 'Pending'
    assert client.post(path + '/claim').status_code == 200
    for actor in context['actors']:
        expected = {str(order.OrderId) for order in context['orders']} if actor == admin else (
            {str(first.OrderId)} if actor == winner else set())
        filtered = {str(first.OrderId)} if winner == admin else set()
        if actor != admin:
            filtered = expected
        assert order_ids(context, actor, assigned_staff_id=str(admin.user_id)) == filtered
        assert order_ids(context, actor) == expected
        context['actor']['value'] = actor
        assert client.get(path).status_code == (200 if actor in (admin, winner) else 404)
        if actor != winner:
            conflict = client.post(path + '/claim')
            assert conflict.status_code == 409 and conflict.json()['code'] == 'order_already_claimed'
    with Session(context['engine']) as session:
        assert session.get(Order, first.OrderId).AssignedStaffId == winner.user_id
        histories = list(session.scalars(select(OrderStatusHistory).where(OrderStatusHistory.OrderId == first.OrderId)))
        assert len(histories) == 1 and histories[0].ChangedByUserId == winner.user_id
        assert all(note.IsRead for note in session.scalars(select(Notification).where(Notification.ReferenceId == first.OrderId)))
        assert all(not note.IsRead for note in session.scalars(select(Notification).where(Notification.ReferenceId == second.OrderId)))


def test_cancelled_missing_and_customer_claims_are_rejected(order_claim):
    context = order_claim
    client = context['client']
    context['actor']['value'] = context['actors'][1]
    cancelled = context['orders'][2]
    response = client.post(f'/admin/orders/{cancelled.OrderId}/claim')
    assert response.status_code == 400 and response.json()['code'] == 'order_not_claimable'
    assert client.post('/admin/orders/00000000-0000-4000-8000-000000000000/claim').status_code == 404
    context['actor']['value'] = context['factory'].actor(context['customer'])
    assert client.post(f'/admin/orders/{context["orders"][0].OrderId}/claim').status_code == 403


def test_failed_notification_resolution_rolls_back_the_claim_and_history(order_claim):
    context = order_claim
    order_id = context['orders'][0].OrderId
    context['actor']['value'] = context['actors'][1]
    with patch.object(NotificationRepository, 'resolve_new_order', side_effect=RuntimeError('resolution failed')):
        result = context['client'].post(f'/admin/orders/{order_id}/claim')
    assert result.status_code == 500
    with Session(context['engine']) as session:
        assert session.get(Order, order_id).AssignedStaffId is None
        assert list(session.scalars(select(OrderStatusHistory).where(OrderStatusHistory.OrderId == order_id))) == []
        assert all(not note.IsRead for note in session.scalars(select(Notification).where(Notification.ReferenceId == order_id)))


@pytest.mark.parametrize('winner_index', [0, 1, 2])
def test_claimed_order_notification_is_hidden_for_every_other_recipient_even_when_read(order_claim, winner_index):
    context = order_claim
    client = context['client']
    first, second, _ = context['orders']
    winner = context['actors'][winner_index]
    notification_path = '/users/me/notifications'
    alert_ids = {}
    for actor in context['actors']:
        context['actor']['value'] = actor
        before = client.get(notification_path).json()
        assert before['Total'] == 2
        alert_ids[actor] = next(note['NotificationId'] for note in before['Items'] if note['ReferenceId'] == str(first.OrderId))
        assert client.get(notification_path + '/unread-count').json()['Count'] == 2
    context['actor']['value'] = winner
    assert client.post(f'/admin/orders/{first.OrderId}/claim').status_code == 200
    for actor in context['actors']:
        context['actor']['value'] = actor
        expected = {str(second.OrderId), str(first.OrderId)} if actor == winner else {str(second.OrderId)}
        for query in ({}, {'is_read': 'true'}, {'is_read': 'false'}):
            result = client.get(notification_path, params=query)
            assert result.status_code == 200, result.text
            items = result.json()['Items']
            refs = {note['ReferenceId'] for note in items}
            filtered = expected
            if query.get('is_read') == 'true':
                filtered = {str(first.OrderId)} if actor == winner else set()
            elif query.get('is_read') == 'false':
                filtered = {str(second.OrderId)}
            assert refs == filtered
            assert result.json()['Total'] == len(filtered)
        page = client.get(notification_path, params={'page_size': 1}).json()
        assert page['Total'] == len(expected) and len(page['Items']) == 1
        assert client.get(notification_path + '/unread-count').json()['Count'] == 1
        stale = client.post(notification_path + '/' + alert_ids[actor] + '/read')
        assert stale.status_code == (200 if actor == winner else 404)
    with Session(context['engine']) as session:
        assert len(list(session.scalars(select(Notification)))) == 6  # Hidden alerts remain stored.


def test_cancelled_unclaimed_order_alerts_are_hidden_but_other_notifications_are_preserved(order_claim):
    context = order_claim
    first = context['orders'][0]
    actor = context['actors'][1]
    with Session(context['engine']) as session:
        session.get(Order, first.OrderId).OrderStatus = 'Cancelled'
        session.add(Notification(UserId=actor.user_id, Title='Cập nhật khác', Content='Lịch sử thông báo',
                                 NotificationType='Order', ReferenceType='Order', ReferenceId=first.OrderId))
        session.commit()
    context['actor']['value'] = actor
    client = context['client']
    response = client.get('/users/me/notifications')
    assert response.status_code == 200, response.text
    assert response.json()['Total'] == 2
    assert {row['Title'] for row in response.json()['Items']} == {'Đơn mới', 'Cập nhật khác'}
    assert client.get('/users/me/notifications/unread-count').json()['Count'] == 2


@pytest.mark.parametrize('first_confirmer', ['Staff', 'Admin'])
def test_notification_visibility_uses_the_resolved_owner_after_admin_intervention(order_claim, first_confirmer):
    context = order_claim
    first = context['orders'][0]
    admin, staff, _ = context['actors']
    with Session(context['engine']) as session:
        row = session.get(Order, first.OrderId)
        row.OrderStatus = 'Confirmed'
        row.AssignedStaffId = admin.user_id if first_confirmer == 'Staff' else staff.user_id
        session.add(OrderStatusHistory(OrderId=first.OrderId, OldStatus='Pending', NewStatus='Confirmed',
            ChangedByUserId=staff.user_id if first_confirmer == 'Staff' else admin.user_id))
        session.commit()
    for actor in context['actors']:
        context['actor']['value'] = actor
        result = context['client'].get('/users/me/notifications')
        assert result.status_code == 200, result.text
        first_visible = any(row['ReferenceId'] == str(first.OrderId) for row in result.json()['Items'])
        assert first_visible == (actor == staff)
        assert context['client'].get('/users/me/notifications/unread-count').json()['Count'] == (2 if actor == staff else 1)
