#!/usr/bin/env bash
# 공개 임베딩 두 조각과 사람이 쓴 질문 목록을 받고 체크섬을 확인한다. 사용법: WORKDIR=~/vector-lab ./fetch.sh
set -euo pipefail
: "${WORKDIR:?WORKDIR를 정하세요}"
mkdir -p "$WORKDIR/data"
H=https://huggingface.co/datasets
get() { # 파일 이름, sha256, 주소
  [ -f "$WORKDIR/data/$1" ] || curl -fsSL --retry 5 -o "$WORKDIR/data/$1" "$3"
  echo "$2  $WORKDIR/data/$1" | sha256sum -c -
}
U=Upstash/wikipedia-2024-06-bge-m3/resolve/ce4e0ea49276d99975816b8bc85a85bf416b8b62
get en-000.parquet b88ae7965b1ec2b39a07c3aad44197b90c4a3da1a386dc293188d287ea854a61 "$H/$U/data/en/000.parquet"
get en-001.parquet 1cf9ad5c812a24ac2a696af5a57084cc9f3e2a0a6c882b2065c594dc53373374 "$H/$U/data/en/001.parquet"
get miracl-en-dev.tsv 25d9e6d17656674fd7aa3b67ee912c71545e664a842b147bfc17e9ff391db3da "$H/miracl/miracl/resolve/5be20db9509754dadad47689368639fcec739c00/miracl-v1.0-en/topics/topics.miracl-v1.0-en-dev.tsv"
