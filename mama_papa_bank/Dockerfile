# Dasselbe Image läuft mit Docker Compose und als Home-Assistant-App.
FROM python:3.13-slim-bookworm
# Home Assistant liest Architektur und Version aus den Metadaten des Images.
ARG BUILD_ARCH
ARG BUILD_VERSION=1.9.1
LABEL io.hass.name="MamaPapaBank" io.hass.description="Virtuelle Taschengeldkonten" io.hass.type="addon" io.hass.arch="${BUILD_ARCH}" io.hass.version="${BUILD_VERSION}"
# Fehlende Zeitzonendaten schon beim Bauen erkennen, bevor automatische Buchungen starten.
RUN python -c "from zoneinfo import ZoneInfo; ZoneInfo('Europe/Berlin')"
EXPOSE 8000
# Der Server muss im Container von außen erreichbar sein. Die Portfreigabe regelt der Betreiber.
ENV BIND=0.0.0.0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Abhängigkeiten zuerst installieren. Bei reinen Änderungen an der Oberfläche kann Docker diesen Schritt wiederverwenden.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Nur Programm und Webdateien kopieren. Die Kontodaten liegen zur Laufzeit unter /data.
COPY server.py statement.py config.json ./
LABEL org.opencontainers.image.source="https://github.com/trs3/MamaPapaBank" org.opencontainers.image.version="${BUILD_VERSION}"
COPY web/ web/
CMD ["python", "server.py"]
