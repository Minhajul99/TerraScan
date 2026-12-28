# Two images. "app" is for the API and the worker, which differ only in the command
# (docker-compose.yml). "explain" adds PyTorch, which only the Grad-CAM service needs.
# Pinned by digest so every build uses the same base (spec §15.8).
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS packages

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

# The rasterio wheel needs libexpat, which the slim image leaves out.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin terrascan

WORKDIR /app
COPY requirements-lock.txt ./
RUN pip install -r requirements-lock.txt

# Both images end without pip: nothing is installed later, and pip brings old copies of
# other packages with it (ADR 0040).
FROM packages AS app
RUN pip uninstall -y pip
COPY config ./config
COPY terrascan ./terrascan
USER terrascan
CMD ["python", "-m", "terrascan.api"]

FROM packages AS explain
COPY requirements-explain-lock.txt ./
RUN pip install -r requirements-explain-lock.txt && pip uninstall -y pip
COPY config ./config
COPY terrascan ./terrascan
USER terrascan
CMD ["python", "-m", "terrascan.explain"]
