# claude-control-room in a container: the control room and every project session run inside it.
# Everything that must survive a rebuild (login, memory, projects, settings) lives in the
# /home/claude volume. See docker/README.md.
FROM debian:13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tmux python3 git curl ca-certificates procps less openssh-client nano \
 && rm -rf /var/lib/apt/lists/*

# Claude Code refuses to skip permissions as root, so the sessions run as a normal user.
ARG UID=1000
RUN useradd --create-home --uid "$UID" --shell /bin/bash claude
USER claude
WORKDIR /home/claude
ENV PATH=/home/claude/.local/bin:$PATH

RUN curl -fsSL https://claude.ai/install.sh | bash

COPY --chown=claude:claude . /opt/claude-control-room

ENV HUB_NAME=control-room \
    PERMISSION_MODE=bypassPermissions
ENTRYPOINT ["/opt/claude-control-room/docker/entrypoint.sh"]
