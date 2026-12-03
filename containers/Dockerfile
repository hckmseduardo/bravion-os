# The build context contains only the generated, checksummed Bravion rootfs.
FROM scratch
ADD rootfs.tar.gz /
ARG BRAVION_VERSION
ARG BRAVION_SOURCE
LABEL org.opencontainers.image.title="Bravion OS Container" \
      org.opencontainers.image.description="LFS developer userspace; terminal edition" \
      org.opencontainers.image.source="https://github.com/hckmseduardo/bravion-os" \
      org.opencontainers.image.version=$BRAVION_VERSION \
      org.opencontainers.image.revision=$BRAVION_SOURCE
ENV HOME=/home/bravion \
    PATH=/home/bravion/.local/bin:/home/bravion/.cargo/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin \
    NPM_CONFIG_PREFIX=/home/bravion/.local \
    LANG=C.UTF-8 \
    TERM=xterm-256color \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
USER 1000:1000
WORKDIR /workspace
CMD ["/bin/bash", "-l"]
