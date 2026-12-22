FROM python:3.11-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . .
ENV TZ=Asia/Shanghai
VOLUME ["/app/data", "/app/out"]

CMD ["python", "-m", "hotradar", "daemon"]
