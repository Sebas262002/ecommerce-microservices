"""
Eventos que ESCUCHA payment-service. Formato común de todo el sistema:
{ "event_id", "event_type", "occurred_at", "source", "data" }
"""

USER_REGISTERED = "user.registered"  # lo publica user-service al registrarse un cliente

# Tipos de evento a los que se suscribe este servicio (= routing keys del binding en RabbitMQ).
SUBSCRIBED_EVENTS = [USER_REGISTERED]
