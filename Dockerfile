# Dockerfile for SoundSnap
# ------------------------
# 1. Use a lightweight Python 3.12 slim image
FROM python:3.12-slim

# 2. Set the working directory inside the container
WORKDIR /app

# 3. Copy requirements.txt and install dependencies (cached layer if requirements change)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copy the application code and database migrations (needed for flask db upgrade)
COPY app/ ./app/
COPY migrations/ ./migrations/

# 5. Set environment defaults (override at runtime with -e or .env)
ENV PORT=8000

# 6. Expose the port the app listens on
EXPOSE 8000

# 7. Default command to start the app with Gunicorn on 0.0.0.0:${PORT}
CMD gunicorn -w 4 -b 0.0.0.0:${PORT} "app:create_app()"
