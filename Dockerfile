FROM python:3.12-slim

# Install system dependencies for OpenCV and MediaPipe
# libgl1-mesa-glx: Required for OpenGL (OpenCV)
# libglib2.0-0: Required for GLib (OpenCV)
# procps: Required for process management (pkill, etc.)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1-mesa-glx \
    libglib2.0-0 \
    procps \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements file
COPY backend/requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application code
COPY . .

# Set environment variables
ENV PYTHONUNBUFFERED=1
# Force pure Python implementation for Protobuf if C++ version causes issues
# ENV PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python 

# Expose the application port
EXPOSE 8000

# Run the application
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
