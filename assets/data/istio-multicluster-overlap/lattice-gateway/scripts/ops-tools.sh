#!/usr/bin/env bash
# [ops instance] kubectl, helm, istioctl, PyYAML, kubeconfig context.
set -euo pipefail; source "$(dirname "$0")/env.sh"
sudo dnf install -y -q bind-utils tar jq openssl python3-pyyaml >/dev/null
mkdir -p ~/bin
curl -fsSLo ~/bin/kubectl "https://dl.k8s.io/release/$KUBECTL_VERSION/bin/linux/arm64/kubectl"; chmod +x ~/bin/kubectl
curl -fsSL https://get.helm.sh/helm-$HELM_VERSION-linux-arm64.tar.gz | tar xz -C ~/bin --strip-components=1 linux-arm64/helm
curl -fsSL "https://github.com/istio/istio/releases/download/$ISTIO_VERSION/istio-$ISTIO_VERSION-linux-arm64.tar.gz" | tar xz -C ~/bin --strip-components=2 "istio-$ISTIO_VERSION/bin/istioctl"
export PATH="$HOME/bin:$PATH"
for c in $CLUSTERS; do aws eks update-kubeconfig --name "$(eks_name "$c")" --alias "$c" >/dev/null; k "$c" get nodes; done
