FROM ubuntu:22.04

RUN apt-get update \
 && apt-get install -y --no-install-recommends procps psmisc iproute2 htop tzdata \
 && ln -sf /usr/share/zoneinfo/Asia/Seoul /etc/localtime \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -m -s /bin/bash agent-admin

ENV AGENT_HOME=/home/agent-admin/agent-app
ENV AGENT_PORT=15034 \
    AGENT_UPLOAD_DIR=$AGENT_HOME/upload_files \
    AGENT_KEY_PATH=$AGENT_HOME/api_keys \
    AGENT_LOG_DIR=/var/log/agent-app
