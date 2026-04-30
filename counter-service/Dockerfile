FROM python:3.11-slim

WORKDIR /app

RUN pip install fastapi uvicorn pydantic aiomysql httpx

COPY . .

EXPOSE 8002

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]