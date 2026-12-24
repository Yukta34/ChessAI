FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY chessai ./chessai
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV CHESSAI_DB=/data/games.db
EXPOSE 5000
CMD ["python", "-m", "chessai", "web", "--host", "0.0.0.0", "--no-browser"]
