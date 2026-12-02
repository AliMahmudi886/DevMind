ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/devmind devmind
COPY backend/migrations migrations
USER 10001:10001
CMD ["python", "-m", "uvicorn", "devmind.api:app", "--host", "0.0.0.0", "--port", "8000"]
