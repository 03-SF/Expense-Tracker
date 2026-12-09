FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CHROME_BIN=/usr/bin/chromium \
    CHROMEDRIVER=/usr/bin/chromedriver \
    BASE_URL=http://expense-app:5000

# Chromium and its matching driver come from the same Debian package set,
# so their versions always agree.
RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium chromium-driver fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /tests

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# The JUnit XML report is written to /reports, which Jenkins mounts from the workspace.
CMD ["pytest", "-v", "-p", "no:cacheprovider", "--junitxml=/reports/report.xml", "/tests"]
