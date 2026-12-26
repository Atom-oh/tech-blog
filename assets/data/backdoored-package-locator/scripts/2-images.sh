#!/usr/bin/env bash
# Build and push the thirteen images. Usage: 2-images.sh            (I7 and I9 are pushed later, by eks-2-pods.sh, because they take over a tag)
#                                      or: 2-images.sh I7 | I9
. "$(dirname "$0")/env.sh"; B=$WORKDIR/build; mkdir -p "$B"; cp "$HERE"/images/* "$HERE/host/make-empty-deb.sh" "$B"
aws ecr get-login-password | docker login --username AWS --password-stdin "$REG" >/dev/null 2>&1
L=public.ecr.aws/docker/library
push(){ # push <id> <repo:tag> <dockerfile> [build args...]   One platform, one plain manifest (no attestations), so the tag points at the image itself.
  local id=$1 ref=$REG/$P/$2 f=$3 a=(); shift 3; for x in "$@"; do a+=(--build-arg "$x"); done
  docker buildx build -q --provenance=false --sbom=false --platform linux/arm64 --label "pkgfind.target=$id" -f "$B/Dockerfile.$f" "${a[@]}" -t "$ref" --load "$B" >/dev/null
  docker push -q "$ref" >/dev/null
  record "$id" "$ref"; }
record(){ local r=${2#$REG/}; local d; d=$(aws ecr describe-images --repository-name "${r%:*}" --image-ids "imageTag=${r##*:}" --query 'imageDetails[0].[imageDigest,imagePushedAt]' --output text); echo -e "$1\t$r\t$d\t$(now)" | tee -a "$OUT/images.tsv"; }
case ${1:-all} in
I7) push I7 moved:stable plain BASE=$L/ubuntu:24.04;;
I9) push I9 sametag:1.0 plain BASE=$L/debian:trixie-slim;;
all)
  push I1 i1:1.0 deb BASE=$L/debian:sid-slim VERSION=2.3-53
  push I2 i2:1.0 deb BASE=$L/ubuntu:26.10 VERSION=2.3-50ubuntu1
  push I3 i3:1.0 deb BASE=$L/ubuntu:26.10 VERSION=2.3-50ubuntu1.1
  push I4 i4:1.0 deb BASE=$L/debian:trixie-slim VERSION=2.3-43
  push I5 i5:1.0 rpm
  push I6 moved:stable deb BASE=$L/ubuntu:24.04 VERSION=2.3-50
  push I8 sametag:1.0 deb BASE=$L/debian:trixie-slim VERSION=2.3-50
  push I10 i10:1.0 copied BASE=$L/debian:trixie-slim
  push I11 i11:1.0 copied BASE=$L/busybox:musl
  push I12 i12:1.0 deb BASE=$L/debian:trixie-slim VERSION=2.3-50
  # Two architectures: the tag points at an index, and each platform has its own manifest digest.
  for a in arm64 amd64; do docker buildx build -q --provenance=false --sbom=false --platform linux/$a -f "$B/Dockerfile.multiarch" --build-arg BASE=$L/debian:sid-slim --build-arg VERSION=2.3-53 -t "$REG/$P/i13:$a" --load "$B" >/dev/null; docker push -q "$REG/$P/i13:$a" >/dev/null; done
  docker buildx imagetools create -t "$REG/$P/i13:1.0" "$REG/$P/i13:arm64" "$REG/$P/i13:amd64" >/dev/null 2>&1; record I13 "$REG/$P/i13:1.0"
  for a in arm64 amd64; do record "I13-$a" "$REG/$P/i13:$a"; done;;
esac
