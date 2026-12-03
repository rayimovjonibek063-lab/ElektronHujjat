FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pdf_service/ /app/pdf_service/

EXPOSE 5001

CMD ["python", "-m", "pdf_service.app"]
