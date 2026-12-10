# F bosqichi: ushbu Dockerfile'da kamida 7 ta xato va yomon amaliyot bor. Toping va tuzating!
FROM python:latest
COPY . .
RUN pip install -r requirements.txt
ENV DATABASE_URL=postgresql://app:Parol123@db:5432/orders
EXPOSE 8000
CMD uvicorn main:app --port 8000
