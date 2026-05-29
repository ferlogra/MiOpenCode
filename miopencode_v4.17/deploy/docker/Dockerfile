FROM python:3.11-slim
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY . /app
RUN pip install --no-cache-dir pyyaml
EXPOSE 8088
USER appuser
CMD ["python", "-m", "miopencode.cli.main", "daemon", "--host", "0.0.0.0", "--port", "8088"]
