FROM python:3.13-slim-bookworm
ARG BUILD_ARCH
ARG BUILD_VERSION=1.0.0
LABEL io.hass.name="MamaPapaBank" io.hass.description="Virtuelle Taschengeldkonten" io.hass.type="addon" io.hass.arch="${BUILD_ARCH}" io.hass.version="${BUILD_VERSION}"
RUN python -c "from zoneinfo import ZoneInfo; ZoneInfo('Europe/Berlin')"
EXPOSE 8000
ENV BIND=0.0.0.0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY server.py .
COPY web/ web/
CMD ["python", "server.py"]
