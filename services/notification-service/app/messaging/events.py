"""
Eventos que ESCUCHA notification-service (los publican los demás servicios).
Formato común: { "event_id", "event_type", "occurred_at", "source", "data" }
"""

USER_REGISTERED = "user.registered"      # user-service
ORDER_CONFIRMED = "order.confirmed"      # order-service
ORDER_REJECTED = "order.rejected"
ORDER_CANCELLED = "order.cancelled"
ORDER_SHIPPED = "order.shipped"
ORDER_DELIVERED = "order.delivered"
PRODUCT_LOW_STOCK = "product.low_stock"  # product-service

# Suscripciones (routing keys del binding en RabbitMQ). "order.*" = todos los order.algo
SUBSCRIPTIONS = [USER_REGISTERED, "order.*", PRODUCT_LOW_STOCK]
