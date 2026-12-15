FROM python:3.12-slim
RUN pip install --no-cache-dir boto3==1.42.97 requests==2.32.5
COPY --chown=65532:65532 controller.py web.py /app/
USER 65532:65532
ENTRYPOINT ["python", "-B", "/app/controller.py"]
