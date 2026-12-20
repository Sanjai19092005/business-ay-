# Backend API
FROM python:3.12-slim AS backend
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Streamlit frontend
FROM python:3.12-slim AS frontend
WORKDIR /app
COPY frontend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY frontend/ ./
EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.port", "8501", "--server.address", "0.0.0.0"]

# Database
FROM postgres:16-alpine AS db
ENV POSTGRES_USER=bi_user
ENV POSTGRES_PASSWORD=bi_password
ENV POSTGRES_DB=bi_analyst
