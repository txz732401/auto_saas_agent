# Dockerfile - Auto SaaS Agent
FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖 (beautifulsoup4 需要 lxml)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY . .

# 数据目录
RUN mkdir -p /app/data /app/output /app/logs

ENV PYTHONUNBUFFERED=1
ENV FLASK_ENV=production

# 默认启动面板
EXPOSE 8766

CMD ["python", "start.py"]
