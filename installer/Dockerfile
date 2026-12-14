# 运行时基镜默认取本地构建产物（installer/Dockerfile-base），
# 可用 --build-arg BASE_IMAGE=<镜像:标签> 覆盖。
ARG BASE_IMAGE=kline-base:python3.11-pg17.12-20261113

FROM --platform=$BUILDPLATFORM node:24-trixie-slim AS web-build
WORKDIR /ui
COPY ui/ ./
ENV NODE_OPTIONS="--max-old-space-size=4096"
RUN npm install --prefer-offline --no-audit && \
    npm run type-check && \
    npm run build-only && \
    npm run build-only-chat && \
    test -s dist/admin/index.html && test -s dist/chat/index.html

FROM ${BASE_IMAGE} AS stage-build
ARG TARGETARCH
ENV VIRTUAL_ENV=/opt/py3
RUN --mount=type=cache,id=kline-apt-lists-${TARGETARCH},target=/mnt/kline-apt-lists,sharing=locked \
    --mount=type=cache,id=kline-apt-archives-${TARGETARCH},target=/mnt/kline-apt-archives,sharing=locked \
    kline_apt() { apt-get -o Dir::State::lists=/mnt/kline-apt-lists \
        -o Dir::Cache::archives=/mnt/kline-apt-archives \
        -o Acquire::Retries=5 -o Acquire::http::Timeout=60 \
        -o Acquire::https::Timeout=60 "$@"; } && \
    kline_apt -o APT::Update::Error-Mode=any update && \
    kline_apt install -y --no-install-recommends gcc g++ gettext libexpat1-dev libffi-dev && \
    apt-get clean all  && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /opt/kline-app
COPY pyproject.toml ./
COPY installer/requirements-silk.txt installer/
RUN --mount=type=cache,target=/root/.cache/uv \
    python -m pip install --no-cache-dir uv && \
    python -m uv pip install --require-hashes --only-binary :all: -r installer/requirements-silk.txt && \
    python -m uv pip install -r pyproject.toml -r installer/requirements-silk.txt && \
    python -m uv pip install --target=/opt/kline-app/sandbox/python-packages requests pymysql psycopg2-binary
COPY --chmod=700 . /opt/kline-app
RUN gcc -shared -fPIC -o ${KLINE_SANDBOX_HOME}/lib/sandbox.so /opt/kline-app/installer/sandbox.c -ldl && \
    rm -rf /opt/kline-app/ui && \
    find /opt/kline-app  -depth \( -name ".git*" -o -name ".docker*" -o -name ".idea*" -o -name ".editorconfig*" -o -name ".prettierrc*" -o -name "README.md" -o -name "poetry.lock" -o -name "pyproject.toml"  \) -exec rm -rf {} + && \
    python /opt/kline-app/apps/manage.py compilemessages && \
    rm -rf /opt/kline-app/installer /opt/kline-app/model
COPY --from=web-build --chmod=700 /ui/dist /opt/kline-app/ui/dist
COPY --from=web-build --chmod=700 /ui/public /opt/kline-app/ui/public

FROM ${BASE_IMAGE}
LABEL org.opencontainers.image.title="Kline"
# Install OCR in the final image, including existing bases built before OCR.
# Do not use a build-only stage or discard Debian's shared copyright notices.
RUN --mount=type=bind,source=installer/ocr,target=/tmp/kline-ocr \
    sed 's/\r$//' /tmp/kline-ocr/install.sh > /tmp/kline-ocr-install.sh && \
    bash /tmp/kline-ocr-install.sh --signed && \
    rm -f /tmp/kline-ocr-install.sh
ARG DOCKER_IMAGE_TAG=dev \
    BUILD_AT \
    GITHUB_COMMIT

ENV KLINE_VERSION="${DOCKER_IMAGE_TAG} (build at ${BUILD_AT}, commit: ${GITHUB_COMMIT})" \
    KLINE_DB_NAME=kline \
    KLINE_DB_HOST=127.0.0.1 \
    KLINE_DB_PORT=5432  \
    KLINE_DB_USER=${POSTGRES_USER} \
    KLINE_DB_PASSWORD=${POSTGRES_PASSWORD} \
    KLINE_DB_MAX_OVERFLOW=80 \
    KLINE_REDIS_HOST=127.0.0.1 \
    KLINE_REDIS_PORT=6379 \
    KLINE_REDIS_DB=0 \
    KLINE_REDIS_PASSWORD=${REDIS_PASSWORD} \
    TIKTOKEN_CACHE_DIR=/opt/kline-app/model/tokenizer/openai-tiktoken-cl100k-base \
    KLINE_EMBEDDING_MODEL_PATH=/opt/kline-app/model/embedding \
    KLINE_EMBEDDING_MODEL_NAME=/opt/kline-app/model/embedding/shibing624_text2vec-base-chinese \
    KLINE_LOCAL_MODEL_HOST=127.0.0.1 \
    KLINE_LOCAL_MODEL_PORT=11636 \
    KLINE_LOCAL_MODEL_PROTOCOL=http \
    PIP_TARGET=/opt/kline/python-packages

WORKDIR /opt/kline-app
COPY --from=stage-build /opt/kline-app /opt/kline-app
COPY --from=stage-build /opt/py3 /opt/py3
COPY --chmod=500 installer/start-*.sh /usr/bin/
RUN sed -i 's/\r$//' /usr/bin/start-all.sh /usr/bin/start-kline.sh /usr/bin/start-postgres.sh /usr/bin/start-redis.sh

HEALTHCHECK --start-period=5m --interval=30s --timeout=8s --retries=3 \
    CMD test -s apps/static/admin/index.html && test -s apps/static/chat/index.html && \
        admin_path=${KLINE_ADMIN_PATH:-/admin} && \
        status=$(curl -fsS --noproxy 127.0.0.1 --max-time 5 -o /dev/null -w '%{http_code}' \
        "http://127.0.0.1:${KLINE_HTTP_LISTEN_PORT:-8080}${admin_path%/}/index.html") && \
        test "$status" = 200 || exit 1

EXPOSE 8080
VOLUME /opt/kline
ENTRYPOINT ["bash", "-c"]
CMD [ "/usr/bin/start-all.sh" ]