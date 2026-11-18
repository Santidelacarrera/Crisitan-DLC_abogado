FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir .
RUN useradd -m orbit && chown -R orbit /app
USER orbit
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
