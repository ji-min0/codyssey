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

# TARGETARCH: arm64(Apple Silicon) 또는 amd64(Intel), Docker가 자동으로 채움
ARG TARGETARCH
RUN --mount=type=bind,source=agent-app-leak,target=/tmp/app \
    mkdir -p $AGENT_UPLOAD_DIR $AGENT_KEY_PATH $AGENT_LOG_DIR \
 && case "$TARGETARCH" in arm64) a=arm64 ;; amd64) a=x86 ;; *) exit 1 ;; esac \
 && install -m 755 /tmp/app/agent-leak-app-$a $AGENT_HOME/agent-leak-app \
 && echo agent_api_key_test > $AGENT_KEY_PATH/secret.key \
 && chown -R agent-admin:agent-admin $AGENT_HOME $AGENT_LOG_DIR

USER agent-admin
WORKDIR $AGENT_HOME
