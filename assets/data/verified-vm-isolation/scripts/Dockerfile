# Verus 0.2026.12.20과 그 버전이 요구하는 Rust 1.100.1. arm64와 x86-64에서 같은 파일을 씁니다.
FROM ubuntu:24.04
ARG TARGETARCH
ENV VERUS=0.2026.12.20.7c69201 RUST=1.100.1 RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip gcc libc6-dev patch python3 && rm -rf /var/lib/apt/lists/*
RUN curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain $RUST
RUN set -e; case "${TARGETARCH:-$(dpkg --print-architecture)}" in \
      arm64) n=arm64; s=56a7e8e065e86b8fb0532f5543c7290061f8c86b0788d15df8b6a8b1f22bb8aa ;; \
      amd64) n=x86;   s=eadaef1792343e7bb8c220d63411d228d898085f5a66bca79e15754cf443b365 ;; \
      *) echo "지원하지 않는 CPU"; exit 1 ;; esac; \
    cd /opt; curl -sSfL -o v.zip https://github.com/verus-lang/verus/releases/download/release/$VERUS/verus-$VERUS-$n-linux.zip; \
    echo "$s  v.zip" | sha256sum -c; unzip -q v.zip; rm v.zip; mv verus-$n-linux verus
ENV PATH=/opt/verus:/opt/cargo/bin:$PATH
WORKDIR /lab
COPY . .
CMD ["bash"]
