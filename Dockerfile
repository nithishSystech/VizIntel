FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt requirements-browser.txt ./
RUN python -m pip install --no-cache-dir -r requirements-browser.txt
COPY tri ./tri
RUN mkdir -p /data && chown pwuser:pwuser /data
USER pwuser
ENTRYPOINT ["python", "-m", "tri"]
CMD ["research", "--version", "2026.3", "--playwright", "--output", "/data/research"]
