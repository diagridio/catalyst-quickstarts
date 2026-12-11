# Use the official Python base image
FROM python:3.12-alpine@sha256:f78d4aeebc7903c6a445e7480e2d765dc0f67e6d235564e66f1f556172e60612

# Set the working directory inside the container
WORKDIR /app

# Expose the port on which the application will run
EXPOSE 5001

# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 /uv /uvx /bin/

# Copy the project file for dependency resolution
COPY pyproject.toml .

# Install build deps, dependencies, and clean up
RUN apk add --no-cache --virtual .build-deps \
  build-base linux-headers \
  && uv pip install --system . \
  && apk del .build-deps

# Copy the rest of the application code
COPY . .

ENV UVICORN_PORT=5001

# Run the FastAPI application using uvicorn server
CMD ["uvicorn", "main:app", "--host", "0.0.0.0"]
