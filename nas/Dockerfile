FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254 AS packages
COPY wheels /wheels
COPY deps.lock /
RUN python -m pip install --disable-pip-version-check --no-cache-dir --no-index --find-links=/wheels --require-hashes --no-deps -r /deps.lock --target /packages
FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENCV_FOR_THREADS_NUM=1
COPY --from=packages /packages /usr/local/lib/python3.11/site-packages/
WORKDIR /app
COPY vision/ vision/
COPY person.onnx /app/person.onnx
COPY surveillance/ surveillance/
USER 65534:65534
ENTRYPOINT ["python","-m","surveillance.chronocam.nas"]
