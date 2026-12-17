FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend /app
ENV APP_ENV=development CRM_DISPAROS_ATIVOS=false WHATSAPP_MODO_SIMULACAO=true IA_RESPOSTAS_AUTOMATICAS=false
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "10000"]
