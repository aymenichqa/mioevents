FROM python:3.12-slim
ARG HORS_LIGNE=0
WORKDIR /app
COPY requirements.txt ./
RUN --mount=type=bind,from=roues,target=/roues \
    if [ "$HORS_LIGNE" = "1" ]; then \
      cd /roues && sha256sum -c SHA256SUMS && \
      pip install --no-cache-dir --no-index --find-links=/roues -r /app/requirements.txt; \
    else \
      pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r /app/requirements.txt; \
    fi
COPY . .
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
