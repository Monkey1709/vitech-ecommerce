"""Read-only, bounded period reports. Aggregate and page in SQL; never load orders one by one.

Sales use historical OrderItems.LineTotal (already contains allocated discounts),
not catalog prices or payment totals. Payments are checked with EXISTS so retries
or split payments cannot multiply sales. Settled zero-value replacement orders need
no new payment transaction. Shipping/refunds are outside this sales report.
Completed exchanges recover the historical cost of units actually restocked,
against the replacement order's delivery period. The active flow has one replacement line.
"""
from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.orm import aliased

from app.models import (Brand, Category, Conversation, Order, OrderItem, PaymentTransaction,
    Product, ProductVariant, PurchaseOrderItem, PurchaseReceipt, PurchaseReceiptItem,
    ReturnRequest, StockAdjustment, Supplier, User, WarrantyRequest)

from .chat import has_messages
from .order_scope import order_is_responsible_to, order_responsible_staff_id


_EXCHANGE_RETURN = aliased(ReturnRequest, name='completed_exchange_return')
_RETURNED_ITEM = aliased(OrderItem, name='returned_order_item')


class StatisticsReportRepository:
    def __init__(self, session):
        self.session = session

    @staticmethod
    def _product_filters(category_id=None, brand_id=None, product_id=None):
        return tuple(column == value for column, value in (
            (Product.CategoryId, category_id), (Product.BrandId, brand_id), (Product.ProductId, product_id)
        ) if value is not None)

    @staticmethod
    def _bucket(column, intervals):
        return case(*[(and_(column >= start, column < end), index)
                      for index, (start, end) in enumerate(intervals)], else_=-1)

    def _order_conditions(self, start, end, *, assigned_staff_id=None, **filters):
        conditions = [Order.OrderedAt >= start, Order.OrderedAt < end]
        product_filters = self._product_filters(**filters)
        if product_filters:
            conditions.append(exists(select(OrderItem.OrderItemId)
                .join(ProductVariant, ProductVariant.ProductVariantId == OrderItem.ProductVariantId)
                .join(Product, Product.ProductId == ProductVariant.ProductId)
                .where(OrderItem.OrderId == Order.OrderId, *product_filters)))
        if assigned_staff_id is not None:
            conditions.append(order_is_responsible_to(assigned_staff_id))
        return conditions

    def order_chart(self, start, end, intervals, **filters):
        bucket = self._bucket(Order.OrderedAt, intervals).label('Bucket')
        query = select(bucket, func.count(Order.OrderId).label('TotalOrders'),
            func.sum(case((Order.OrderStatus.in_(('Delivered', 'Completed')), 1), else_=0)).label('DeliveredOrders'),
            func.sum(case((Order.OrderStatus == 'Cancelled', 1), else_=0)).label('CancelledOrders'),
            func.sum(case((Order.OrderStatus.in_(('Pending', 'Confirmed', 'Processing', 'Shipping')), 1), else_=0)).label('InProgressOrders')
        ).where(*self._order_conditions(start, end, **filters)).group_by(bucket).order_by(bucket)
        return self.session.execute(query).mappings().all()

    def _sold_lines(self, *columns, start, end, assigned_staff_id=None, **filters):
        """Read historical line amounts; EXISTS prevents duplicate payment joins."""
        successful_payment = exists().where(PaymentTransaction.OrderId == Order.OrderId,
            PaymentTransaction.TransactionType == 'Payment', PaymentTransaction.Status == 'Success')
        # An even exchange is marked Paid at creation without collecting new money.
        settled_zero_exchange = and_(Order.SourceReturnRequestId.is_not(None),
            Order.TotalAmount == 0, Order.PaymentStatus == 'Paid')
        query = (select(*columns).select_from(OrderItem)
            .join(Order, Order.OrderId == OrderItem.OrderId)
            .join(ProductVariant, ProductVariant.ProductVariantId == OrderItem.ProductVariantId)
            .join(Product, Product.ProductId == ProductVariant.ProductId)
            .outerjoin(_EXCHANGE_RETURN, and_(
                _EXCHANGE_RETURN.ReturnRequestId == Order.SourceReturnRequestId,
                _EXCHANGE_RETURN.RequestType == 'Exchange', _EXCHANGE_RETURN.Status == 'Completed',
                _EXCHANGE_RETURN.RestockedQuantity > 0))
            .outerjoin(_RETURNED_ITEM, _RETURNED_ITEM.OrderItemId == _EXCHANGE_RETURN.OrderItemId)
            .where(Order.OrderStatus.in_(('Delivered', 'Completed')),
                Order.DeliveredAt >= start, Order.DeliveredAt < end,
                or_(successful_payment, settled_zero_exchange), *self._product_filters(**filters)))
        if assigned_staff_id is not None:
            query = query.where(order_is_responsible_to(assigned_staff_id))
        return query

    @staticmethod
    def _returned_cost():
        # No restock is zero; a restock with missing historical cost remains unknown.
        return case((_EXCHANGE_RETURN.ReturnRequestId.is_(None), 0),
            (_RETURNED_ITEM.UnitCost > 0, _RETURNED_ITEM.UnitCost * _EXCHANGE_RETURN.RestockedQuantity),
            else_=None)

    @staticmethod
    def _line_cost_missing():
        return or_(OrderItem.UnitCost <= 0, and_(_EXCHANGE_RETURN.ReturnRequestId.is_not(None),
            or_(_RETURNED_ITEM.UnitCost.is_(None), _RETURNED_ITEM.UnitCost <= 0)))

    @classmethod
    def _sales_totals(cls):
        return (func.sum(OrderItem.LineTotal).label('Revenue'),
            func.sum(OrderItem.Quantity).label('Quantity'),
            func.sum(OrderItem.UnitCost * OrderItem.Quantity - func.coalesce(cls._returned_cost(), 0)).label('KnownCost'),
            func.sum(case((cls._line_cost_missing(), 1), else_=0)).label('LinesMissingCost'))

    def sales_chart(self, start, end, intervals, **filters):
        bucket = self._bucket(Order.DeliveredAt, intervals).label('Bucket')
        query = self._sold_lines(bucket, *self._sales_totals(),
            func.count(func.distinct(Order.OrderId)).label('TotalOrders'), start=start, end=end, **filters)
        return self.session.execute(query.group_by(bucket).order_by(bucket)).mappings().all()

    def _products(self, start, end, *, by_variant=False, **filters):
        columns = (Product.ProductId, Product.Name.label('ProductName'),
            Category.Name.label('CategoryName'), Brand.Name.label('BrandName'))
        if by_variant:
            columns += (ProductVariant.ProductVariantId, ProductVariant.VariantName, ProductVariant.Sku)
        query = self._sold_lines(*columns, *self._sales_totals(), start=start, end=end, **filters)
        return (query.join(Category, Category.CategoryId == Product.CategoryId)
            .join(Brand, Brand.BrandId == Product.BrandId).group_by(*columns)).subquery()

    def sales_details(self, start, end, *, offset, limit, sort='revenue_desc', by_variant=False, **filters):
        """Aggregate products or individual SKUs before pagination/sorting."""
        grouped = self._products(start, end, by_variant=by_variant, **filters)
        total = int(self.session.scalar(select(func.count()).select_from(grouped)) or 0)
        profit = case((grouped.c.LinesMissingCost == 0, grouped.c.Revenue - grouped.c.KnownCost), else_=None)
        margin = case((grouped.c.Revenue > 0, profit * 100 / grouped.c.Revenue), else_=None)
        column = {'revenue': grouped.c.Revenue, 'quantity': grouped.c.Quantity,
            'cost': case((grouped.c.LinesMissingCost == 0, grouped.c.KnownCost), else_=None),
            'profit': profit, 'margin': margin, 'name': grouped.c.ProductName}[sort.rsplit('_', 1)[0]]
        direction = column.asc() if sort.endswith('_asc') else column.desc()
        query = select(grouped).order_by(direction.nulls_last(), grouped.c.ProductName, grouped.c.ProductId,
            *([grouped.c.ProductVariantId] if by_variant else [])).offset(offset).limit(limit)
        return self.session.execute(query).mappings().all(), total

    def top_products(self, start, end, **filters):
        grouped = self._products(start, end, **filters)
        query = select(grouped).order_by(grouped.c.Revenue.desc(), grouped.c.ProductId).limit(5)
        return self.session.execute(query).mappings().all()

    def product_quantities(self, product_ids, start, end, *, by_variant=False):
        """Declared opening stock plus period receipts; current stock is grouped separately."""
        if not product_ids:
            return {}
        identifier = ProductVariant.ProductVariantId if by_variant else ProductVariant.ProductId
        received = self.session.execute(select(identifier.label('QuantityId'),
            func.sum(PurchaseReceiptItem.Quantity).label('ReceivedQuantity'))
            .select_from(PurchaseReceiptItem)
            .join(PurchaseReceipt, PurchaseReceipt.PurchaseReceiptId == PurchaseReceiptItem.PurchaseReceiptId)
            .join(PurchaseOrderItem, PurchaseOrderItem.PurchaseOrderItemId == PurchaseReceiptItem.PurchaseOrderItemId)
            .join(ProductVariant, ProductVariant.ProductVariantId == PurchaseOrderItem.ProductVariantId)
            .where(identifier.in_(product_ids), PurchaseReceipt.ReceivedAt >= start,
                PurchaseReceipt.ReceivedAt < end).group_by(identifier)).mappings().all()
        opening = self.session.execute(select(identifier.label('QuantityId'),
            func.sum(StockAdjustment.QuantityAfter).label('OpeningQuantity'))
            .select_from(StockAdjustment)
            .join(ProductVariant, ProductVariant.ProductVariantId == StockAdjustment.ProductVariantId)
            .where(identifier.in_(product_ids), StockAdjustment.AdjustmentType == 'Opening',
                StockAdjustment.CreatedAt < end).group_by(identifier)).mappings().all()
        stock = self.session.execute(select(identifier.label('QuantityId'),
            func.sum(ProductVariant.StockQuantity).label('StockQuantity'))
            .where(identifier.in_(product_ids), ProductVariant.IsDeleted.is_(False))
            .group_by(identifier)).mappings().all()
        result = {row['QuantityId']: {'ReceivedQuantity': row['ReceivedQuantity']} for row in received}
        for row in opening:
            quantities = result.setdefault(row['QuantityId'], {})
            quantities['ReceivedQuantity'] = quantities.get('ReceivedQuantity', 0) + row['OpeningQuantity']
        for row in stock:
            result.setdefault(row['QuantityId'], {})['StockQuantity'] = row['StockQuantity']
        return result

    def sales_lines(self, start, end, *, offset, limit, variant_id=None, **filters):
        query = self._sold_lines(OrderItem.OrderItemId, Order.OrderId, Order.OrderCode, Order.DeliveredAt,
            Product.ProductId, OrderItem.ProductName, OrderItem.VariantInfo, OrderItem.Sku,
            OrderItem.UnitCost, OrderItem.UnitPrice, OrderItem.Quantity, OrderItem.LineTotal,
            self._returned_cost().label('ReturnedCost'), self._line_cost_missing().label('MissingCost'),
            start=start, end=end, **filters)
        if variant_id is not None:
            query = query.where(ProductVariant.ProductVariantId == variant_id)
        total = int(self.session.scalar(select(func.count()).select_from(query.subquery())) or 0)
        query = query.order_by(Order.DeliveredAt.desc(), Order.OrderCode, OrderItem.OrderItemId)
        return self.session.execute(query.offset(offset).limit(limit)).mappings().all(), total

    def cancelled_orders(self, start, end, *, offset, limit, **filters):
        return self._orders_by_status(start, end, ('Cancelled',), (Order.CancelReason,),
            offset=offset, limit=limit, **filters)

    def delivered_orders(self, start, end, *, offset, limit, **filters):
        return self._orders_by_status(start, end, ('Delivered', 'Completed'),
            (Order.DeliveredAt, Order.OrderStatus), offset=offset, limit=limit, **filters)

    def _orders_by_status(self, start, end, statuses, columns, *, offset, limit, **filters):
        # Match the order-report cohort: placement date and current status, regardless of payment.
        conditions = [*self._order_conditions(start, end, **filters), Order.OrderStatus.in_(statuses)]
        total = int(self.session.scalar(select(func.count(Order.OrderId)).where(*conditions)) or 0)
        customer = aliased(User, name='order_customer')
        handler = aliased(User, name='order_handler')
        query = (select(Order.OrderId, Order.OrderCode, Order.OrderedAt,
            func.coalesce(customer.FullName, Order.ReceiverName).label('CustomerName'),
            Order.TotalAmount, *columns, handler.FullName.label('AssignedStaffName')).select_from(Order)
            .outerjoin(customer, customer.UserId == Order.CustomerId)
            .outerjoin(handler, handler.UserId == order_responsible_staff_id()).where(*conditions)
            .order_by(Order.OrderedAt.desc(), Order.OrderId.desc()).offset(offset).limit(limit))
        return self.session.execute(query).mappings().all(), total

    def cancellation_reasons(self, start, end, **filters):
        reason = func.coalesce(func.nullif(func.trim(Order.CancelReason), ''), 'Không ghi lý do').label('Reason')
        count = func.count(Order.OrderId).label('TotalOrders')
        query = (select(reason, count).where(*self._order_conditions(start, end, **filters),
            Order.OrderStatus == 'Cancelled').group_by(reason).order_by(count.desc(), reason).limit(10))
        return self.session.execute(query).mappings().all()

    def workload(self, *, assigned_staff_id=None):
        def count(model, *conditions):
            return select(func.count()).select_from(model).where(*conditions).scalar_subquery()
        # Same waiting queue as /admin/conversations/unassigned. No message bodies loaded.
        pending_conditions = [Order.OrderStatus == 'Pending']
        if assigned_staff_id is not None:
            pending_conditions.append(order_is_responsible_to(assigned_staff_id))
        return self.session.execute(select(
            count(Order, *pending_conditions).label('PendingOrders'),
            count(Conversation, Conversation.Status == 'Open', Conversation.Mode == 'Staff',
                Conversation.AssignedStaffId.is_(None), has_messages()).label('WaitingChats'),
            count(ReturnRequest, ReturnRequest.Status == 'Pending').label('PendingReturns'),
            count(WarrantyRequest, WarrantyRequest.Status == 'New', WarrantyRequest.ReceivedAt.is_(None)).label('NewWarranties')
        )).mappings().one()

    def options(self):
        # Include inactive/deleted products so historical filters remain usable.
        categories = self.session.execute(select(Category.CategoryId.label('Id'), Category.Name).order_by(Category.Name, Category.CategoryId)).mappings().all()
        brands = self.session.execute(select(Brand.BrandId.label('Id'), Brand.Name).order_by(Brand.Name, Brand.BrandId)).mappings().all()
        products = self.session.execute(select(Product.ProductId.label('Id'), Product.Name, Product.CategoryId, Product.BrandId).order_by(Product.Name, Product.ProductId)).mappings().all()
        suppliers = self.session.execute(select(Supplier.SupplierId.label('Id'), Supplier.Name).order_by(Supplier.Name, Supplier.SupplierId)).mappings().all()
        return {'Categories': categories, 'Brands': brands, 'Products': products, 'Suppliers': suppliers}
