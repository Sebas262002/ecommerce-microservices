"""
Pruebas de las VALIDACIONES de entrada (app/schemas/auth.py).
(En Spring serían las pruebas de un DTO con @Valid, @Email, @Size, @Pattern...)

Estas reglas son la última barrera: aunque alguien se salte el front y llame
a la API con Postman, no puede registrar datos inválidos.
"""

import pytest
from pydantic import ValidationError

from app.schemas.auth import RegisterRequest


def registro(**overrides) -> dict:
    """Un registro VÁLIDO; cada prueba cambia solo el campo que quiere romper."""
    data = {"email": "nuevo@test.com", "password": "Segura123!", "full_name": "Usuario Nuevo"}
    data.update(overrides)
    return data


def test_registro_valido_se_acepta():
    request = RegisterRequest(**registro())

    assert request.email == "nuevo@test.com"


@pytest.mark.parametrize(
    ("password", "falta"),
    [
        ("segura123!", "una mayúscula"),
        ("SEGURA123!", "una minúscula"),
        ("SeguraSeg!", "un número"),
        ("Segura1234", "un carácter especial"),
    ],
)
def test_contrasena_debil_es_rechazada_y_dice_que_falta(password, falta):
    # @parametrize = la misma prueba con 4 datos distintos (como @ParameterizedTest en JUnit).
    with pytest.raises(ValidationError) as error:
        RegisterRequest(**registro(password=password))

    assert falta in str(error.value)


def test_el_mensaje_lista_todo_lo_que_falta():
    with pytest.raises(ValidationError) as error:
        RegisterRequest(**registro(password="solominusculas"))

    mensaje = str(error.value)
    assert "una mayúscula" in mensaje
    assert "un número" in mensaje
    assert "un carácter especial" in mensaje


@pytest.mark.parametrize("password", ["Ab1!", "Ab1!xyz"])  # 4 y 7 caracteres
def test_contrasena_de_menos_de_8_caracteres_es_rechazada(password):
    with pytest.raises(ValidationError):
        RegisterRequest(**registro(password=password))


def test_contrasena_de_mas_de_72_caracteres_es_rechazada():
    with pytest.raises(ValidationError):
        RegisterRequest(**registro(password="Aa1!" * 19))  # 76 caracteres


@pytest.mark.parametrize("email", ["sin-arroba.com", "a@", "@test.com", "con espacio@test.com"])
def test_email_invalido_es_rechazado(email):
    with pytest.raises(ValidationError):
        RegisterRequest(**registro(email=email))


@pytest.mark.parametrize("full_name", ["", "A", "x" * 151])
def test_nombre_muy_corto_o_muy_largo_es_rechazado(full_name):
    with pytest.raises(ValidationError):
        RegisterRequest(**registro(full_name=full_name))
