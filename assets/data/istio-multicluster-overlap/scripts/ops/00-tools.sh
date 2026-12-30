#!/usr/bin/env bash
# Tools and kubeconfig contexts c1/c2. Run after 50-api-endpoint.sh: c1 is reached through the resource endpoint.
source "$(dirname "$0")/common.sh"
sudo dnf install -y -q bind-utils make tar jq openssl >/dev/null
mkdir -p ~/bin
curl -fsSLo ~/bin/kubectl "https://dl.k8s.io/release/v1.36.2/bin/linux/arm64/kubectl"; chmod +x ~/bin/kubectl
curl -fsSL https://get.helm.sh/helm-v3.21.3-linux-arm64.tar.gz | tar xz -C ~/bin --strip-components=1 linux-arm64/helm
curl -fsSL "https://github.com/istio/istio/releases/download/$ISTIO_VERSION/istio-$ISTIO_VERSION-linux-arm64.tar.gz" | tar xz -C ~
aws eks update-kubeconfig --name "$C1" --alias c1 >/dev/null
aws eks update-kubeconfig --name "$C2" --alias c2 >/dev/null
k1 get nodes; k2 get nodes
