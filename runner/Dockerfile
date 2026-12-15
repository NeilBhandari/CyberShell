FROM python:3.13-slim
RUN python -m pip install --no-cache-dir pytest==9.2.0
ENV PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
COPY check.py /opt/check.py
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["sh", "-c", "mkdir src && cd src && tar -xf - && { timeout 45 python /opt/check.py > /tmp/result 2>&1; code=$?; tail -c 4000 /tmp/result; echo; echo CYBERSHELL_CASES; head -c 400000 /tmp/cases.json; exit $code; }"]
