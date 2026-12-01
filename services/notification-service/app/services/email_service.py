"""
Arma y envía los correos por SMTP (equivale a JavaMailSender + Thymeleaf en Spring).

En desarrollo el servidor SMTP es MAILPIT (localhost:1025): atrapa los correos y los
muestra en http://localhost:8025. NO salen a internet.
En producción se cambia SMTP_HOST/SMTP_PORT por un proveedor real (SendGrid, Amazon SES...)
sin tocar el código.
"""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

# autoescape: si un nombre trae "<script>", se muestra como texto y no se ejecuta.
_jinja = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html"]),
)


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    html: str
    text: str  # versión en texto plano (para clientes de correo que no muestran HTML)


def render(template: str, to: str, subject: str, text: str, **context: Any) -> Email:
    html = _jinja.get_template(f"{template}.html").render(**context)
    return Email(to=to, subject=subject, html=html, text=text)


def send(email: Email) -> None:
    """Envía UN correo. Si el servidor de correo falla, lanza la excepción (se reintenta afuera)."""
    msg = EmailMessage()
    msg["From"] = formataddr((settings.smtp_from_name, settings.smtp_from))
    msg["To"] = email.to
    msg["Subject"] = email.subject
    msg.set_content(email.text)                    # texto plano
    msg.add_alternative(email.html, subtype="html")  # versión bonita en HTML

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(msg)
