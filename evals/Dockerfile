FROM python:3.12-slim
ENV PIP_ROOT_USER_ACTION=ignore PIP_DISABLE_PIP_VERSION_CHECK=1
COPY --from=node:22-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:22-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && apt-get update && apt-get install -y --no-install-recommends git ca-certificates ripgrep \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g opencode-ai@1.18.15 @earendil-works/pi-coding-agent@1.10.0 \
 && pip install --no-cache-dir pytest==9.1.1
COPY dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl \
 && git config --system user.name eval && git config --system user.email eval@example.com \
 && git config --system init.defaultBranch work --replace-all
WORKDIR /work
