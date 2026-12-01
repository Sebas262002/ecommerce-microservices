# Enunciado: Plataforma de Pedidos en Línea (microservicios)

> **Stack:** Python 3.11+ · FastAPI · SQL Server (Docker) · RabbitMQ · JWT · Docker Compose · Postman

---

## 1. Contexto

**MercaTech S.A.** (empresa ficticia) vende productos tecnológicos por internet. Hoy tiene un sistema monolítico con estos problemas:

- Se venden productos sin stock.
- Se cobran pedidos que después no se pueden despachar.
- Cuando falla el módulo de pagos, se cae toda la tienda.

La empresa quiere migrar a **microservicios**. Cada área del negocio pasa a ser un servicio independiente, y un pedido solo se confirma si **todos** los servicios involucrados están de acuerdo.

---

## 2. Microservicios

| # | Servicio | Responsabilidad | Base de datos |
|---|---|---|---|
| 1 | **api-gateway** | Único punto de entrada. Enruta, valida el JWT y propaga el `X-Request-ID`. | — |
| 2 | **user-service** | Registro, login, JWT, perfiles, direcciones de envío y roles. | `user_db` |
| 3 | **product-service** | Catálogo, precios y **stock** (reservar, confirmar y liberar). | `product_db` |
| 4 | **payment-service** | Billetera de cada cliente (saldo), cobros y reembolsos. | `payment_db` |
| 5 | **order-service** | Carrito y pedidos. **Orquesta** a los demás servicios. | `order_db` |
| 6 | **notification-service** | Escucha eventos y envía correos. | `notification_db` |

**Roles:** `CLIENTE`, `ADMIN`.

---

## 3. Por qué se necesitan unos a otros

### 3.1 Mapa de dependencias

```
                         ┌─────────────┐
   Cliente ────────────▶ │ api-gateway │
                         └──────┬──────┘
                                │
        ┌───────────────┬───────┴───────┬────────────────┐
        ▼               ▼               ▼                ▼
 ┌──────────────┐ ┌───────────────┐ ┌─────────────────┐ ┌───────────────┐
 │ user-service │ │product-service│ │ payment-service │ │ order-service │
 └──────▲───────┘ └──────▲────────┘ └────────▲────────┘ └───────┬───────┘
        │                │                   │                  │
        │                └───────────────────┼──────────────────┤ HTTP
        └────────────────────────────────────┴──────────────────┘
                                                                │ eventos
                      ┌──────────────────────┐   ┌──────────┐   │
   user-service ◀──── │ notification-service │◀──│ RabbitMQ │◀──┘
      (HTTP)          └──────────────────────┘   └──────────┘
```

### 3.2 Matriz de dependencias

| Servicio | Necesita a… | Para… | Tipo |
|---|---|---|---|
| order-service | user-service | Validar que el cliente esté activo y obtener la dirección de envío | HTTP |
| order-service | product-service | Obtener precios actuales y **reservar / confirmar / liberar stock** | HTTP |
| order-service | payment-service | **Cobrar** el pedido o **reembolsar** si se cancela | HTTP |
| payment-service | user-service | Crear la billetera cuando se registra un usuario | Evento `user.registered` |
| notification-service | user-service | Obtener el email y el nombre del destinatario | HTTP |
| notification-service | order-service | Recibir eventos de pedidos | Evento |
| notification-service | product-service | Recibir alertas de stock bajo | Evento |

**Si cualquiera de estos servicios falla, un pedido no puede completarse:** sin user-service no hay cliente validado, sin product-service no hay stock y sin payment-service no hay cobro.

---

## 4. Flujo principal: confirmar un pedido (Saga orquestada)

Cuando el cliente confirma su carrito, el **order-service** coordina este flujo:

```
 1. order-service ──▶ user-service      ¿El cliente existe, está activo y tiene dirección?
 2. order-service ──▶ product-service   Dame los precios actuales de estos productos
 3. order-service ──▶ product-service   RESERVA el stock (queda apartado, no vendido)
 4. order-service ──▶ payment-service   COBRA el total
 5. order-service ──▶ product-service   CONFIRMA la reserva (descuenta el stock definitivamente)
 6. order-service ──▶ RabbitMQ          publica order.confirmed
 7. notification-service                envía el correo de confirmación
```

### 4.1 Compensaciones (qué pasa si algo falla)

| Falla en el paso… | Qué debe hacer order-service | Estado final del pedido | HTTP |
|---|---|---|---|
| 1 – cliente inactivo | Nada más | No se crea | `403` |
| 3 – sin stock | Nada más | `RECHAZADO` | `409` |
| 4 – saldo insuficiente | **Liberar** la reserva de stock | `RECHAZADO` | `402` |
| 4 – payment-service caído | **Liberar** la reserva de stock | `RECHAZADO` | `503` |
| 5 – error al confirmar | **Reembolsar** el pago y **liberar** el stock | `RECHAZADO` | `503` |

**Regla de oro:** después de un pedido rechazado, el stock y el saldo del cliente tienen que quedar **exactamente igual** que antes.

### 4.2 Estados de un pedido

```
PENDIENTE ──▶ CONFIRMADO ──▶ ENVIADO ──▶ ENTREGADO
    │              │
    ▼              ▼
RECHAZADO     CANCELADO  (reembolso + devolución de stock)
```

- Solo se puede **cancelar** un pedido `CONFIRMADO`. Si ya está `ENVIADO`, se devuelve **409**.
- Solo un ADMIN puede marcar un pedido como `ENVIADO` o `ENTREGADO`.

---

## 5. Requerimientos funcionales

### 5.1 user-service
| ID | Requerimiento |
|---|---|
| RF-01 | Registrar cliente → publica `user.registered`. |
| RF-02 | Login → JWT con `sub`, `role` y `exp`. |
| RF-03 | Ver y actualizar mi perfil. |
| RF-04 | CRUD de mis direcciones de envío (una marcada como principal). |
| RF-05 | (ADMIN) Listar usuarios, activar y desactivar. |
| RF-06 | (Interno) Obtener un usuario con su dirección principal. |

### 5.2 product-service
| ID | Requerimiento |
|---|---|
| RF-07 | Listar productos (público), con filtros por categoría y precio, y paginación. |
| RF-08 | Ver el detalle de un producto (público). |
| RF-09 | (ADMIN) CRUD de productos y categorías. |
| RF-10 | (ADMIN) Reponer stock. |
| RF-11 | (Interno) Obtener los precios de varios productos. |
| RF-12 | (Interno) **Reservar** stock para un pedido. Todo o nada: si un producto no alcanza, no se reserva ninguno. |
| RF-13 | (Interno) **Confirmar** la reserva de un pedido. |
| RF-14 | (Interno) **Liberar** la reserva de un pedido. |
| RF-15 | Publicar `product.low_stock` cuando el stock disponible baja de 5 unidades. |

**Regla:** `stock_disponible = stock_total - stock_reservado`. Una reserva que no se confirma en 10 minutos se libera sola.

### 5.3 payment-service
| ID | Requerimiento |
|---|---|
| RF-16 | Crear la billetera automáticamente al consumir `user.registered` (saldo inicial 0). |
| RF-17 | Consultar mi saldo y mis movimientos. |
| RF-18 | Recargar saldo (simulado). |
| RF-19 | (Interno) **Cobrar** un pedido. |
| RF-20 | (Interno) **Reembolsar** un pedido. |

**Reglas:**
- El saldo nunca puede quedar negativo.
- Cobrar dos veces el mismo pedido **no** debe descontar dos veces (idempotencia por `order_id`).
- Cada movimiento queda registrado (tipo, monto, pedido, fecha).

### 5.4 order-service
| ID | Requerimiento |
|---|---|
| RF-21 | Agregar, modificar y quitar productos de mi carrito. |
| RF-22 | Ver mi carrito con precios actualizados (consulta al product-service). |
| RF-23 | **Confirmar el carrito** → ejecuta la Saga de la sección 4. |
| RF-24 | Listar mis pedidos y ver el detalle. |
| RF-25 | Cancelar un pedido → reembolso + liberación de stock → publica `order.cancelled`. |
| RF-26 | (ADMIN) Listar todos los pedidos y cambiar su estado → publica `order.shipped` y `order.delivered`. |

**Reglas:**
- El pedido guarda una **copia** del precio y del nombre de cada producto al momento de comprar. Si el precio cambia después, el pedido no cambia.
- Un pedido tiene un código legible: `ORD-AAAA-NNNNNN`.

### 5.5 notification-service
| Evento | Correo a |
|---|---|
| `user.registered` | El cliente (bienvenida). |
| `order.confirmed` | El cliente (resumen del pedido). |
| `order.rejected` | El cliente (motivo). |
| `order.cancelled` | El cliente (confirmación del reembolso). |
| `order.shipped` / `order.delivered` | El cliente. |
| `product.low_stock` | Todos los ADMIN. |

- Idempotente por `event_id`. Hasta 3 reintentos y después queda `FALLIDA`.
- En desarrollo, los correos van a **Mailpit**.

---

## 6. Requerimientos no funcionales

| ID | Requerimiento |
|---|---|
| RNF-01 | Un contenedor de SQL Server con 5 bases de datos. Cada servicio tiene su propio usuario de BD, sin acceso a las bases de los demás. |
| RNF-02 | Los endpoints `/internal/**` se protegen con un header `X-Service-Key` y el gateway nunca los expone. |
| RNF-03 | Toda llamada HTTP entre servicios tiene timeout. Si el servicio destino no responde → `503`. |
| RNF-04 | `GET /health` y `GET /health/ready` en cada servicio. |
| RNF-05 | Migraciones con Alembic. Configuración por variables de entorno con `.env.example`. |
| RNF-06 | Formato de error uniforme: `{"error": "CODIGO", "message": "...", "request_id": "..."}`. |
| RNF-07 | Logs JSON con `request_id` propagado por HTTP y dentro de los eventos. |
| RNF-08 | `Dockerfile` por servicio y `docker compose up` levanta todo. |
| RNF-09 | pytest en cada servicio + CI en GitHub Actions (ruff, pytest, Newman). |
| RNF-10 | Montos con `Decimal` / `NUMERIC(12,2)`, **nunca** `float`. |

---

## 7. Casos de prueba (Postman)

Todos pasan por el gateway. Cada request lleva tests automáticos y guarda en variables los datos que se reutilizan.

### Preparación
| # | Caso | Esperado |
|---|---|---|
| P1 | Registrar cliente | `201` + billetera creada con saldo 0 |
| P2 | Login | `200` + JWT |
| P3 | ADMIN crea producto con stock 10 | `201` |
| P4 | Cliente recarga 1000 de saldo | `200` |

### Flujo feliz
| # | Caso | Esperado |
|---|---|---|
| F1 | Agregar 2 unidades al carrito | `200` |
| F2 | Confirmar carrito | `201`, pedido `CONFIRMADO` |
| F3 | Ver producto | Stock disponible = 8 |
| F4 | Ver saldo | Saldo = 1000 − total |
| F5 | Mailpit | Llegó el correo de confirmación |

### Fallas y compensaciones
| # | Caso | Esperado |
|---|---|---|
| X1 | Pedir 50 unidades (no hay stock) | `409`, pedido `RECHAZADO`, saldo intacto |
| X2 | Pedido mayor que el saldo | `402`, pedido `RECHAZADO`, **stock intacto** (se liberó la reserva) |
| X3 | Detener payment-service y confirmar | `503`, **stock intacto** |
| X4 | Cancelar pedido `CONFIRMADO` | `200`, saldo devuelto y stock devuelto |
| X5 | Cancelar pedido `ENVIADO` | `409` |
| X6 | Cliente desactivado confirma carrito | `403` |
| X7 | Comprar hasta dejar el stock en 4 | Correo `low_stock` a los ADMIN |

### Seguridad
| # | Caso | Esperado |
|---|---|---|
| S1 | Confirmar carrito sin token | `401` |
| S2 | CLIENTE crea producto | `403` |
| S3 | CLIENTE ve el pedido de otro cliente | `404` |
| S4 | Llamar una ruta `/internal/` desde el gateway | `404` |

---

## 8. Decisiones de diseño (documentar en `docs/adr/`)

1. ¿Saga **orquestada** (order-service dirige) o **coreografiada** (solo eventos)? El enunciado pide orquestada: justifica qué ganas y qué pierdes.
2. Cómo evitar que dos pedidos simultáneos reserven la misma última unidad (bloqueo pesimista, optimista o `UPDATE ... WHERE stock >= x`).
3. Cómo liberar las reservas vencidas (tarea programada, TTL…).
4. Qué pasa si el reembolso de una compensación también falla.
5. HS256 o RS256 para el JWT.
6. Implementación del gateway.

---

## 9. Estructura del repositorio

```
mercatech-platform/
├── services/
│   ├── api-gateway/
│   ├── user-service/
│   ├── product-service/
│   ├── payment-service/
│   ├── order-service/
│   └── notification-service/
├── postman/
├── docs/ (ENUNCIADO.md, architecture.md, adr/)
├── .github/workflows/ci.yml
├── docker-compose.yml
├── .env.example
└── README.md
```

Cada servicio tiene **su propia estructura completa**:

```
order-service/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── deps.py
│   │   └── v1/
│   │       ├── router.py
│   │       ├── endpoints/        # cart.py, orders.py
│   │       └── internal/         # (si expone endpoints internos)
│   ├── core/                     # config.py, security.py, exceptions.py, logging.py
│   ├── db/                       # base.py, session.py
│   ├── models/                   # cart.py, order.py, order_item.py
│   ├── schemas/
│   ├── repositories/
│   ├── services/                 # order_service.py, saga.py
│   ├── clients/                  # user_client.py, product_client.py, payment_client.py
│   └── messaging/                # publisher.py / consumer.py, events.py
├── alembic/
├── tests/ (unit/, integration/)
├── Dockerfile
├── .env.example
├── requirements.txt
└── README.md
```

| Servicio | `clients/` (a quién llama) | `messaging/` | `internal/` |
|---|---|---|---|
| api-gateway | todos (proxy) | — | — |
| user-service | — | publisher | ✅ |
| product-service | — | publisher | ✅ reservar, confirmar, liberar |
| payment-service | — | consumer | ✅ cobrar, reembolsar |
| order-service | user, product, payment | publisher | — |
| notification-service | user | consumer | — |

---

## 10. Plan de entregas

| Hito | Alcance | Postman |
|---|---|---|
| **0** | Monorepo + compose: SQL Server (5 bases), RabbitMQ, Mailpit | — |
| **1** | user-service | P1 (sin billetera), P2 |
| **2** | product-service (con reservas) | P3; reservar y liberar a mano |
| **3** | payment-service + evento `user.registered` | P1 completo, P4 |
| **4** | order-service + Saga | F1–F4, X1–X6 |
| **5** | notification-service | F5, X7 |
| **6** | api-gateway | Toda la colección por el gateway; S1–S4 |
| **7** | Docker, health, logs, tests, CI | Pipeline en verde |

---

## 11. Extras opcionales

- Patrón Outbox en order-service.
- Circuit breaker en los `clients/`.
- shipping-service (7.º servicio): calcula el costo de envío según la dirección.
- Cupones de descuento.
- Prometheus + Grafana.
- Frontend en React + TypeScript.
