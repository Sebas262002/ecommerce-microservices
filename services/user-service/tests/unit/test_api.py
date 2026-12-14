"""
Pruebas de los ENDPOINTS (HTTP) de user-service, con TestClient (equivale a MockMvc en Spring).

Las peticiones pasan por TODO el camino real: rutas, validación, JWT, roles y
manejadores de errores. Solo la base de datos es falsa (ver conftest.py).
"""

from unittest.mock import MagicMock

import pytest

from app.api.v1.endpoints import auth as auth_endpoints
from app.core.config import settings
from app.main import app
from app.schemas.auth import TokenResponse
from tests.conftest import expired_token_for, make_user, token_for


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def assert_error(response, status: int, code: str) -> None:
    """Todos los errores del sistema tienen el MISMO formato: {"error": ..., "message": ...}."""
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"] == code
    assert body["message"]


# ============================================================
#  Autenticación: GET /api/v1/users/me
# ============================================================


def test_mi_perfil_con_token_valido(client, users_in_db):
    user = make_user()
    users_in_db[user.id] = user

    response = client.get("/api/v1/users/me", headers=bearer(token_for(user)))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == user.email
    assert "password_hash" not in body  # NUNCA se devuelve el hash


def test_el_token_tambien_puede_venir_en_la_cookie(client, users_in_db):
    # Así lo usa el front: la cookie HttpOnly que JavaScript no puede leer.
    user = make_user()
    users_in_db[user.id] = user
    client.cookies.set(settings.cookie_name, token_for(user))

    response = client.get("/api/v1/users/me")

    assert response.status_code == 200


def test_sin_token_da_401(client):
    response = client.get("/api/v1/users/me")

    assert_error(response, 401, "NOT_AUTHENTICATED")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_token_falso_da_401(client):
    assert_error(client.get("/api/v1/users/me", headers=bearer("no.es.un.jwt")), 401, "INVALID_TOKEN")


def test_token_vencido_da_401_token_expired(client, users_in_db):
    user = make_user()
    users_in_db[user.id] = user

    response = client.get("/api/v1/users/me", headers=bearer(expired_token_for(user)))

    assert_error(response, 401, "TOKEN_EXPIRED")


def test_token_de_un_usuario_que_ya_no_existe_da_401(client):
    # Token bien firmado, pero el usuario fue borrado de la BD.
    response = client.get("/api/v1/users/me", headers=bearer(token_for(make_user())))

    assert_error(response, 401, "INVALID_TOKEN")


def test_usuario_desactivado_no_puede_usar_su_token(client, users_in_db):
    user = make_user(is_active=False)
    users_in_db[user.id] = user

    response = client.get("/api/v1/users/me", headers=bearer(token_for(user)))

    assert_error(response, 403, "USER_INACTIVE")


# ============================================================
#  Roles: /api/v1/admin/users (solo ADMIN)
# ============================================================


def test_cliente_no_puede_entrar_al_panel_admin(client, users_in_db):
    cliente = make_user(role="CLIENTE")
    users_in_db[cliente.id] = cliente

    response = client.get("/api/v1/admin/users", headers=bearer(token_for(cliente)))

    assert_error(response, 403, "FORBIDDEN")


def test_admin_sin_token_da_401_y_no_403(client):
    assert_error(client.get("/api/v1/admin/users"), 401, "NOT_AUTHENTICATED")


# ============================================================
#  Endpoints internos: solo otros microservicios (X-Service-Key)
# ============================================================


@pytest.mark.parametrize("headers", [{}, {"X-Service-Key": "clave-equivocada"}])
def test_endpoint_interno_sin_la_clave_correcta_da_401(client, headers):
    response = client.get("/internal/users/admins", headers=headers)

    assert_error(response, 401, "INVALID_SERVICE_KEY")


def test_un_jwt_de_usuario_no_sirve_para_endpoints_internos(client, users_in_db):
    admin = make_user(role="ADMIN")
    users_in_db[admin.id] = admin

    response = client.get("/internal/users/admins", headers=bearer(token_for(admin)))

    assert_error(response, 401, "INVALID_SERVICE_KEY")


# ============================================================
#  Login: la cookie de sesión
# ============================================================


def test_login_correcto_deja_la_cookie_httponly(client):
    fake_service = MagicMock()
    fake_service.login.return_value = TokenResponse(access_token="token-de-prueba", expires_in=1800)
    app.dependency_overrides[auth_endpoints.get_auth_service] = lambda: fake_service

    response = client.post("/api/v1/auth/login", json={"email": "a@test.com", "password": "Clave123!"})

    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert f"{settings.cookie_name}=token-de-prueba" in cookie
    assert "HttpOnly" in cookie  # JavaScript no puede leerla (protege contra XSS)
    assert "samesite=strict" in cookie.lower()  # no viaja desde otros sitios (protege contra CSRF)


def test_logout_borra_la_cookie(client):
    response = client.post("/api/v1/auth/logout")

    assert response.status_code == 204
    assert f'{settings.cookie_name}=""' in response.headers["set-cookie"]


# ============================================================
#  Formato uniforme de errores (404, 405, 422)
# ============================================================


def test_ruta_que_no_existe_da_404_con_el_formato_del_sistema(client):
    assert_error(client.get("/api/v1/no-existe"), 404, "NOT_FOUND")


def test_metodo_equivocado_da_405_con_el_formato_del_sistema(client):
    assert_error(client.put("/api/v1/auth/login", json={}), 405, "METHOD_NOT_ALLOWED")


def test_json_mal_escrito_da_422_indicando_el_cuerpo(client):
    response = client.post(
        "/api/v1/auth/login", content=b"{esto no es json", headers={"Content-Type": "application/json"}
    )

    assert_error(response, 422, "VALIDATION_ERROR")
    assert response.json()["details"][0]["field"] == "body"


def test_registro_con_contrasena_debil_da_422_con_el_detalle(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "nuevo@test.com", "password": "debil", "full_name": "Usuario Nuevo"},
    )

    assert_error(response, 422, "VALIDATION_ERROR")
    campos = [d["field"] for d in response.json()["details"]]
    assert "password" in campos
