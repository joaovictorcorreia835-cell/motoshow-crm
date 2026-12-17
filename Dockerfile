FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend /app
COPY --from=frontend /frontend/dist /app/static
ENV APP_ENV=development CRM_DISPAROS_ATIVOS=false WHATSAPP_MODO_SIMULACAO=true IA_RESPOSTAS_AUTOMATICAS=false
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "10000"]
