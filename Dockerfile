FROM python:3.11-slim

# LibreOffice for DOCX -> PDF. Fonts so templates look right.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui fonts-dejavu fonts-liberation fonts-crosextra-carlito fonts-crosextra-caladea libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY ui ./ui
COPY scripts ./scripts
COPY templates ./templates
COPY sample_data ./sample_data
RUN python scripts/make_templates.py

ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "ui/streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501"]
