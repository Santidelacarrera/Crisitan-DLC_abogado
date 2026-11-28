FROM python:3.12-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# INSTALL_EXTRAS="[embeddings]" agrega la busqueda semantica local; "[dev,embeddings]" para correr las pruebas.
ARG INSTALL_EXTRAS=""
# Las dependencias se instalan antes de copiar el codigo (con un paquete vacio): un cambio de codigo no las reinstala.
COPY pyproject.toml ./
RUN mkdir app && touch app/__init__.py     && pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir ".${INSTALL_EXTRAS}"
COPY . .
RUN pip install --no-cache-dir --no-deps --force-reinstall .
# El volumen de documentos se monta en /data/storage: si la carpeta no existe en la imagen, Docker la crea como root
# y la API (usuario orbit) no puede guardar archivos. Un volumen nuevo hereda este dueno.
RUN useradd -m orbit && mkdir -p /data/storage && chown -R orbit /app /data
USER orbit
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
