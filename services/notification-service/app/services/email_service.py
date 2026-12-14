import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

_jinja = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html"]),
)


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    html: str
    text: str


def render(template: str, to: str, subject: str, text: str, **context: Any) -> Email:
    # El asunto también va al <title> del HTML (lo muestran algunos clientes de correo).
    html = _jinja.get_template(f"{template}.html").render(**{"subject": subject, **context})
    return Email(to=to, subject=subject, html=html, text=text)


def send(email: Email) -> None:
    """Envía UN correo. Si el servidor de correo falla, lanza la excepción (se reintenta afuera)."""
    msg = EmailMessage()
    msg["From"] = formataddr((settings.smtp_from_name, settings.smtp_from))
    msg["To"] = email.to
    msg["Subject"] = email.subject
    msg.set_content(email.text)
    msg.add_alternative(email.html, subtype="html")

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(msg)
