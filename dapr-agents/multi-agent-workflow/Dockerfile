# Use the official Python base image
FROM python:3.13-alpine@sha256:758d04216452bb905dc25d2c34792b88c111eb4306b754a4cabb655293fca8a5

# Set the working directory inside the container
WORKDIR /app

# Expose the port on which the application will run
EXPOSE 8003

# Copy requirements first so Docker cache is efficient
COPY requirements.txt .

# Install build deps, pip install and clean up
RUN apk add --no-cache --virtual .build-deps \
  build-base linux-headers \
  && pip install --no-cache-dir -r requirements.txt \
  && apk del .build-deps

# Copy the rest of the application code
COPY . .

ENV UVICORN_PORT=8003

# Run the Multi-Agent Workflow
CMD ["python", "main.py"]

