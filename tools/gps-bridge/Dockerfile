FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt bridge.py ./
RUN pip install --no-cache-dir -r requirements.txt
USER nobody
CMD ["python", "bridge.py"]
