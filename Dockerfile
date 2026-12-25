FROM debian:trixie-slim AS build

ARG BLOOD_VERSION=0.0.23
ARG BLOOD_SHA256_AMD64=22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a
ARG BLOOD_SHA256_ARM64=d91624e00ac7560d213b17b6e0e44bd147710971a15a4fbd6985bf6efb506d7e

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates clang curl git libc6-dev lld musl-dev

RUN set -eu; \
    case "$(dpkg --print-architecture)" in \
        amd64) host=linux-x86_64; sum=$BLOOD_SHA256_AMD64 ;; \
        arm64) host=linux-arm64; sum=$BLOOD_SHA256_ARM64 ;; \
        *) echo "Blood has no build for this architecture" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/blood.tar.gz \
        "https://github.com/anomalyco/blood/releases/download/v$BLOOD_VERSION/blood-$BLOOD_VERSION-$host.tar.gz"; \
    echo "$sum  /tmp/blood.tar.gz" | sha256sum -c -; \
    mkdir /opt/blood; \
    tar -xzf /tmp/blood.tar.gz -C /opt/blood; \
    rm /tmp/blood.tar.gz
ENV PATH="/opt/blood:$PATH"

WORKDIR /src
COPY package.blood package.lock ./
COPY src/ ./src/
# A static, size-optimized binary, so the final image needs no other file.
RUN blood pkg fetch \
    && blood build --target "$(uname -m)-unknown-linux-musl" --opt z --lto full -o /gkbroker

FROM scratch
COPY --from=build /gkbroker /gkbroker
USER 65532:65532
EXPOSE 8000
CMD ["/gkbroker"]
