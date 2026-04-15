# Stage 1 — Build React frontend
FROM node:20-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# Stage 2 — Python runtime
FROM python:3.11-slim
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY api/       ./api/
COPY pipeline/  ./pipeline/
COPY Agent1/    ./Agent1/
COPY Agent2/    ./Agent2/
COPY Agent3/    ./Agent3/
COPY --from=frontend-build /app/frontend/dist ./frontend/dist

RUN mkdir -p "input data" output

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
