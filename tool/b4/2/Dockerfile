FROM ubuntu:22.04

RUN apt-get update \
 && apt-get install -y --no-install-recommends procps psmisc iproute2 htop tzdata \
 && ln -sf /usr/share/zoneinfo/Asia/Seoul /etc/localtime \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -m -s /bin/bash agent-admin
