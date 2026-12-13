# 账实通库存对账与智能归因系统 V3.0
# 容器化部署：docker build -t kcdz:v3 . && docker run -d -p 8501:8501 -v $(pwd)/data:/data kcdz:v3
FROM python:3.11-slim

# 时区与中文环境
ENV TZ=Asia/Shanghai \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    KCDZ_DB=/data/kcdz.db

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . ./

# 数据库放在挂载卷里，容器重建不丢历史批次
RUN mkdir -p /data
VOLUME ["/data"]

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health')" || exit 1

CMD ["python", "-m", "streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
