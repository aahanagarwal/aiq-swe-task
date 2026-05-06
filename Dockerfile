# ============================================================
# Guarded AI Agent — Multi-Runtime Dockerfile
# ============================================================
# This Dockerfile builds a unified environment with:
#   1. Python 3.11 (for FastAPI and Streamlit)
#   2. Node.js (for npx-based MCP servers)
#   3. SQLite & build essentials

FROM python:3.11-slim

# Install system dependencies and Node.js
RUN apt-get update && apt-get install -y \
    curl \
    git \
    build-essential \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Ensure the data directory exists and is writable
RUN mkdir -p /app/data && chmod 777 /app/data

# Expose ports for FastAPI (8000) and Streamlit (8501)
# Note: On Render, you will deploy two separate services using this same Dockerfile.
EXPOSE 8000
EXPOSE 8501

# Command is typically overridden in render.yaml or the Render dashboard.
# Backend: uvicorn src.interfaces.api.main:app --host 0.0.0.0 --port 8000
# Frontend: streamlit run src/interfaces/dashboard/app.py --server.port 8501 --server.address 0.0.0.0
CMD ["uvicorn", "src.interfaces.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
