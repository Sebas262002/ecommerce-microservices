# MercaTech · E-commerce con microservicios

[![CI](https://github.com/Sebas262002/ecommerce-microservices/actions/workflows/ci.yml/badge.svg)](https://github.com/Sebas262002/ecommerce-microservices/actions/workflows/ci.yml)

Tienda online de tecnología construida con **microservicios en Python (FastAPI)**,
**SQL Server**, **RabbitMQ** y un frontend en **Angular + PrimeNG**.

> Esta guía explica **cómo levantar todo en local** (Windows, CMD) y **a qué URLs entrar**.

---

## 📦 Qué hay en el proyecto

| Pieza | Puerto | Qué hace |
|---|---|---|
| **user-service** | 8001 | Registro, login (JWT RS256 en cookie), perfil, direcciones, administración de usuarios |
| **product-service** | 8002 | Categorías, productos, stock y reservas de stock |
| **payment-service** | 8003 | Billetera de cada cliente: saldo, recargas, cobros y reembolsos |
| **order-service** | 8004 | Carrito y pedidos (la **Saga** que coordina la compra) |
| **notification-service** | 8005 | Correos automáticos (bienvenida, pedidos, stock bajo) a Mailpit |
| **api-gateway** | 8000 | **Puerta de entrada única**: reparte cada petición al servicio correcto y nunca expone `/internal` |
| **Frontend Angular** | 4200 | La tienda (repositorio aparte: `ecommerce-web`) |
| **SQL Server** | 1433 | Base de datos (una base por microservicio) |
| **RabbitMQ** | 5672 / 15672 | Mensajería entre microservicios (eventos) |
| **Mailpit** | 1025 / 8025 | Bandeja de correo **de pruebas** (no envía correos reales) |

---

## ✅ Requisitos

- **Docker Desktop**
- **Python 3.14** (con `py` disponible en la terminal)
- **ODBC Driver 18 for SQL Server**
- **Node.js** y **Angular CLI** (solo para el frontend)

---

## 1️⃣ Infraestructura (Docker)

Abre **Docker Desktop** y, en una ventana de **CMD**:

```cmd
cd C:\Users\passisti\Videos\24112026\helpdesk-api
```

**SQL Server** (se creó a mano con `docker run`, por eso se prende así):

```cmd
docker start ecommerce-sqlserver
```

**RabbitMQ y Mailpit** (están en el `docker-compose.yml`):

```cmd
docker compose up -d rabbitmq mailpit
```

**Comprobar** que los 3 estén corriendo:

```cmd
docker ps
```

Deben aparecer `ecommerce-sqlserver`, `ecommerce-rabbitmq` y `ecommerce-mailpit`.

> SQL Server tarda unos **15 segundos** en estar listo después de prenderlo.

### 🔐 Accesos de la infraestructura

| Qué | URL | Usuario | Contraseña |
|---|---|---|---|
| 🐰 **RabbitMQ** | http://localhost:15672 | `ecommerce` | `ecommerce_pass` |
| 📧 **Mailpit** | http://localhost:8025 | *(no pide)* | *(no pide)* |
| 🗄️ **SQL Server** (DBeaver) | `localhost:1433` | `sa` | ver `MSSQL_SA_PASSWORD` en `.env` |

> Credenciales **solo de desarrollo local** (están en `.env.example`).

---

## 2️⃣ Microservicios (una ventana de CMD por cada uno)

Cada microservicio tiene **su propio entorno virtual (`.venv`)**. Siempre hay que **activar el de su carpeta**:
al activarlo, la línea empieza con `(.venv)`.

> **No cierres** estas ventanas mientras trabajas: si cierras una, ese servicio se apaga.

### 👤 user-service (8001)

```cmd
cd C:\Users\passisti\Videos\24112026\helpdesk-api\services\user-service
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8001
```

### 📦 product-service (8002)

```cmd
cd C:\Users\passisti\Videos\24112026\helpdesk-api\services\product-service
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8002
```

### 💳 payment-service (8003)

```cmd
cd C:\Users\passisti\Videos\24112026\helpdesk-api\services\payment-service
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8003
```

### 🛒 order-service (8004)

```cmd
cd C:\Users\passisti\Videos\24112026\helpdesk-api\services\order-service
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8004
```

> order-service **necesita** a los otros tres prendidos (user, product y payment).

### 📧 notification-service (8005)

```cmd
cd C:\Users\passisti\Videos\24112026\helpdesk-api\services\notification-service
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8005
```

> Escucha RabbitMQ y manda los correos a **Mailpit**: ábrelo en http://localhost:8025 para verlos.

### 🚪 api-gateway (8000)

```cmd
cd C:\Users\passisti\Videos\24112026\helpdesk-api\services\api-gateway
.venv\Scripts\activate
uvicorn app.main:app --reload --port 8000
```

> Con el gateway prendido, **Postman y Angular llaman solo a `http://localhost:8000`**.
> El gateway reenvía cada ruta a su servicio:
>
> | Ruta | Servicio |
> |---|---|
> | `/api/v1/auth`, `/api/v1/users`, `/api/v1/admin/users` | user-service |
> | `/api/v1/categories`, `/api/v1/products`, `/api/v1/admin/products` | product-service |
> | `/api/v1/wallet` | payment-service |
> | `/api/v1/cart`, `/api/v1/orders`, `/api/v1/admin/orders` | order-service |
> | `/api/v1/admin/notifications` | notification-service |
> | `/internal/...` | ❌ **404**: nunca se expone afuera |

---

## 3️⃣ Frontend Angular (4200)

```cmd
cd C:\Users\passisti\Videos\24112026\ecommerce-web
ng serve
```

> Si `ng` no se reconoce, usa `npx ng serve`.

---

## 🌐 URLs

### La tienda

| Qué | URL |
|---|---|
| 🛍️ **Tienda (Angular)** | http://localhost:4200 |

### Microservicios

| Servicio | ¿Está vivo? | ¿Está listo? | Documentación (Swagger) |
|---|---|---|---|
| **api-gateway** ⭐ | http://localhost:8000/health | http://localhost:8000/health/ready *(revisa los 5 servicios a la vez)* | — |
| user-service | http://localhost:8001/health | http://localhost:8001/health/ready | http://localhost:8001/docs |
| product-service | http://localhost:8002/health | http://localhost:8002/health/ready | http://localhost:8002/docs |
| payment-service | http://localhost:8003/health | http://localhost:8003/health/ready | http://localhost:8003/docs |
| order-service | http://localhost:8004/health | http://localhost:8004/health/ready | http://localhost:8004/docs |
| notification-service | http://localhost:8005/health | http://localhost:8005/health/ready | http://localhost:8005/docs |

> En `/docs` FastAPI genera **solo** una página con **todos los endpoints**, y se pueden probar desde ahí
> (como Swagger UI en Spring Boot).
>
> Abrir `http://localhost:8004` **sin nada más** da `404`: es normal, los servicios son **APIs**, no páginas web.

### Herramientas

| Herramienta | URL | Usuario | Contraseña |
|---|---|---|---|
| 🐰 **RabbitMQ** (panel de administración) | http://localhost:15672 | `ecommerce` | `ecommerce_pass` |
| 📧 **Mailpit** (bandeja de correos de prueba) | http://localhost:8025 | — | — |
| 🗄️ **SQL Server** (DBeaver) | `localhost:1433` | `sa` | ver `MSSQL_SA_PASSWORD` en `.env` |

> Son credenciales **solo de desarrollo local**. Están en los archivos `.env` / `.env.example`.

---

## 👤 Usuarios de prueba

| Rol | Email | Contraseña |
|---|---|---|
| **ADMIN** | `admin@example.com` | `Admin12345` |
| **CLIENTE** | se registra desde Postman o la tienda | mínimo 8 caracteres |

> El ADMIN se crea **solo** al arrancar user-service (valores `FIRST_ADMIN_*` del `.env`).

---

## 🚦 Orden recomendado para arrancar

```
1. Docker Desktop
2. docker start ecommerce-sqlserver
3. docker compose up -d rabbitmq mailpit
4. user-service      (8001)
5. product-service   (8002)
6. payment-service   (8003)
7. order-service     (8004)
8. notification-service (8005)
9. api-gateway       (8000)
10. ng serve         (4200)
```

Total: **7 ventanas de CMD** (6 servicios + el frontend).
Para comprobar que todo está bien: http://localhost:8000/health/ready debe decir `"status": "ready"`.

---

## 🛠️ Problemas comunes

| Si ves... | Solución |
|---|---|
| `"uvicorn" no se reconoce...` | Falta activar el entorno: `.venv\Scripts\activate` (debe aparecer `(.venv)`) |
| `/health/ready` responde `"database": "error"` | SQL Server está apagado: `docker start ecommerce-sqlserver` |
| `address already in use` / puerto ocupado | Ese servicio ya está corriendo en otra ventana |
| El catálogo dice *"No se pudo conectar"* | product-service (8002) está apagado |
| El login no funciona | user-service (8001) está apagado |
| La tienda muestra *"Tu sesión expiró"* al recargar | Es a propósito: la sesión es **no persistente** (F5 = iniciar sesión de nuevo) |
| Cambié un `.env` y no se nota | Los `.env` no se recargan solos: **Ctrl + C** y vuelve a ejecutar `uvicorn` |
| `No existe la clave ... jwt_public.pem` | Genera las claves: en `services/user-service` ejecuta `python scripts/generate_jwt_keys.py` |

---

## 🔄 Pipeline (CI con GitHub Actions)

Archivo: [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Se ejecuta solo en cada push y en cada Pull Request hacia `main`.

| Etapa | Qué hace |
|---|---|
| **Lint** | `ruff` revisa el código Python (reglas en [`ruff.toml`](ruff.toml)) |
| **Seguridad** | `bandit` busca código inseguro: inyección SQL, contraseñas en el código, `eval`... |
| **Pruebas** | `pytest` + cobertura, por servicio (sin base de datos: usa mocks). Los 6 servicios |
| **SonarCloud** | Calidad, bugs, vulnerabilidades y cobertura. **Quality Gate obligatorio**: si el código nuevo no cumple (cobertura ≥ 80%, sin bugs ni vulnerabilidades, duplicación ≤ 3%), el pipeline falla (config: [`sonar-project.properties`](sonar-project.properties)) |
| **Docker** | Construye la imagen de los 6 servicios en paralelo y comprueba que su código carga |

Para revisar en tu PC lo mismo que revisa el pipeline:
```cmd
pip install ruff==0.17.6 bandit==1.9.4
ruff check services                          :: lint
ruff check services --fix                    :: arreglar lo que se pueda arreglar automáticamente
bandit -r services/user-service/app          :: seguridad (repetir por cada servicio)
```

Pruebas unitarias de un servicio (dentro de su carpeta y con su `.venv` activado):
```cmd
pip install -r requirements-dev.txt
pytest                      :: correr las pruebas
pytest --cov=app            :: además, ver el % de código probado
```

## 🔑 Primera vez en otra computadora

1. Copia cada `.env.example` a `.env` (en la raíz y en cada servicio).
2. Crea el entorno de cada servicio:
   ```cmd
   cd services\user-service
   py -3.14 -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
   (repetir en product-service, payment-service, order-service, notification-service y api-gateway)
3. Genera las claves del JWT (solo en user-service):
   ```cmd
   python scripts/generate_jwt_keys.py
   ```
4. Crea las bases y tablas en SQL Server (script en DBeaver), incluida la secuencia de pedidos:
   ```sql
   CREATE SEQUENCE dbo.order_code_seq AS BIGINT START WITH 1 INCREMENT BY 1;  -- en order_db
   ```
   Y el catálogo de estados de pedido (textos, colores e íconos que muestra el front). Se ejecuta en `order_db`:
   `services/order-service/scripts/001_order_statuses.sql`. Se puede correr varias veces sin problema.
