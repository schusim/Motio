FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sensor_simulator/device_simulator/ device_simulator/
CMD ["python", "-m", "device_simulator"]