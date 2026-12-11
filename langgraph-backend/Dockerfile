FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RESEARCH_SOURCE=akshare RESEARCH_BROWSER_PATH=/usr/bin/chromium
ENV RESEARCH_SKILL_DIR=/app/skills/research/references RESEARCH_SKILL_V2_DIR=/app/skills/research-v2/references
RUN apt-get update && apt-get install -y --no-install-recommends chromium && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY langgraph-backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY langgraph-backend /app/langgraph-backend
COPY skills /app/skills
CMD ["sh", "-c", "uvicorn app:app --app-dir langgraph-backend --host 0.0.0.0 --port ${PORT:-4321}"]
