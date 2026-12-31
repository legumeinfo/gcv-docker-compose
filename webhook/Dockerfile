# The webhook listener in proxy/webhook.yml: adnanh/webhook, with what ./gcvctl needs to
# start instances through the host's Docker socket.
FROM almir/webhook:2.8.3
# The socket belongs to the host's Docker user, root in the container under rootless Docker.
USER root
RUN apk add --no-cache docker-cli docker-cli-buildx python3 py3-yaml
# Alpine's Compose 2.40 requires XDG_RUNTIME_DIR even when DOCKER_SOCKET is set.
COPY --from=docker/compose-bin:v5.8.1 /docker-compose /usr/libexec/docker/cli-plugins/docker-compose
COPY entrypoint.sh refresh.sh hooks.yaml /etc/gcv-webhook/
ENTRYPOINT ["/bin/sh", "/etc/gcv-webhook/entrypoint.sh"]
