FROM python:3.12-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . .
# INSTALL_EXTRAS="[embeddings]" agrega la busqueda semantica local; "[dev,embeddings]" para correr las pruebas.
ARG INSTALL_EXTRAS=""
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir ".${INSTALL_EXTRAS}"
RUN useradd -m orbit && chown -R orbit /app
USER orbit
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
