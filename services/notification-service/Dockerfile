# ============================================================
#  Imagen Docker de notification-service  (puerto 8005)
# ============================================================
# Construir (desde esta carpeta):  docker build -t mercatech/notification-service .
#
# Los SECRETOS NO van dentro de la imagen: se copia SOLO la carpeta app/
# (y .dockerignore excluye .env y keys/ por si acaso). Se pasan al levantar el
# contenedor: variables de entorno y un volumen con las claves.
# (Equivale al Dockerfile de un .jar de Spring Boot: FROM eclipse-temurin + java -jar.)

FROM python:3.14-slim

# Python sin archivos .pyc, logs al instante (sin buffer) y pip sin caché.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Driver ODBC 18 de Microsoft: lo necesita pyodbc para conectarse a SQL Server.
# packages-microsoft-prod.deb agrega el repositorio de Microsoft con su clave de firma.
#   --proto =https --tlsv1.2: curl SOLO acepta HTTPS (no se deja redirigir a HTTP inseguro).
# (curl y gnupg se instalan solo para descargarlo y después se quitan: imagen más liviana.)
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gnupg ca-certificates \
 && . /etc/os-release \
 && curl -fsSL --proto '=https' --tlsv1.2 -o /tmp/ms.deb "https://packages.microsoft.com/config/debian/${VERSION_ID}/packages-microsoft-prod.deb" \
 && dpkg -i /tmp/ms.deb && rm /tmp/ms.deb \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 unixodbc \
 && apt-get purge -y curl gnupg \
 && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1) Primero SOLO las dependencias: si el código cambia pero las librerías no,
#    Docker reutiliza esta capa y el build es mucho más rápido.
#    Seguridad de la cadena de suministro:
#      requirements.lock  -> versiones EXACTAS (no "la última que haya")
#      --require-hashes   -> cada paquete debe coincidir con su hash (no fue alterado)
#      --only-binary      -> solo paquetes ya compilados (wheels): no ejecuta scripts de instalación
COPY requirements.lock .
RUN pip install --require-hashes --only-binary=:all: -r requirements.lock

# 2) Después el código: SOLO lo que el servicio necesita para correr (nada de .env, tests, etc.).
COPY app ./app

# Seguridad: el contenedor NO corre como root.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8005

# Docker revisa cada 30 s que el servicio responda en /health.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8005/health', timeout=4)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8005"]
