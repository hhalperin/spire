FROM python:3.12-slim-bookworm AS worker
COPY tools/isolation/guard.sh /guard.sh
USER 10001:10001
WORKDIR /tmp
ENTRYPOINT ["/bin/sh","/guard.sh","python3","-I","-S","-"]

FROM node:22-bookworm-slim AS checker
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
WORKDIR /opt/check
COPY tools/project/package*.json ./
RUN npm ci --ignore-scripts --no-audit && \
    node_modules/.bin/playwright install --with-deps --only-shell chromium && \
    chmod -R a+rX /opt/browsers
COPY tools/project/verify.mjs ./
COPY tools/isolation/guard.sh /guard.sh
USER 10002:10002
WORKDIR /tmp
ENTRYPOINT ["/bin/sh","/guard.sh","node","/opt/check/verify.mjs"]
