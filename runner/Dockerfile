FROM python:3.13-slim
RUN python -m pip install --no-cache-dir pytest==9.2.0
ENV PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["sh", "-c", "mkdir src && cd src && tar -xf - && { timeout 45 python -m pytest -q --tb=short -p no:cacheprovider > /tmp/result 2>&1; code=$?; tail -c 4000 /tmp/result; exit $code; }"]
