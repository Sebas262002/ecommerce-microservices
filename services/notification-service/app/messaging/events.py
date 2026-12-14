USER_REGISTERED = "user.registered"
ORDER_CONFIRMED = "order.confirmed"
ORDER_REJECTED = "order.rejected"
ORDER_CANCELLED = "order.cancelled"
ORDER_SHIPPED = "order.shipped"
ORDER_DELIVERED = "order.delivered"
PRODUCT_LOW_STOCK = "product.low_stock"

SUBSCRIPTIONS = [USER_REGISTERED, "order.*", PRODUCT_LOW_STOCK]
