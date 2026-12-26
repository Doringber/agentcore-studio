FROM python:3.12-slim
WORKDIR /app
COPY apps/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY apps/api /app/apps/api
COPY agentcore /app/agentcore
COPY evals /app/evals
COPY data /app/data
ENV AGENTCORE_STUDIO_ROOT=/app
ENV PYTHONPATH=/app/apps/api:/app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--app-dir", "/app/apps/api", "--host", "0.0.0.0", "--port", "8000"]
