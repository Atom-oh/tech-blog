FROM public.ecr.aws/lambda/microvms:al2023-minimal
RUN dnf install -y python3 && dnf clean all
COPY app.py /app/app.py
EXPOSE 8080 9000
CMD ["python3", "/app/app.py"]
