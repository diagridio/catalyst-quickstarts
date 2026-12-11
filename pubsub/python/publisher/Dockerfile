# Use the official Python base image
FROM python:3.14-alpine@sha256:612257d84643cd0004760235eac1b33ca0b4b7d45910a9644033020e9a316487

# Set the working directory inside the container
WORKDIR /app

# Expose the port on which the application will run
EXPOSE 5001

# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 /uv /uvx /bin/

# Copy the project file to the working directory
COPY pyproject.toml .

# Install the Python dependencies
RUN uv pip install --system .

# Copy the application code to the working directory
COPY . .

ENV UVICORN_PORT=5001

# Run the FastAPI application using uvicorn server
CMD ["uvicorn", "main:app", "--host", "0.0.0.0"] 