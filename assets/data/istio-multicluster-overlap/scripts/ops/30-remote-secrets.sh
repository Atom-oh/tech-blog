#!/usr/bin/env bash
# Exchange remote secrets. The server URL stays the normal EKS endpoint name; DNS in the other VPC
# resolves it to the resource endpoint. Secrets go straight from one cluster to the other.
source "$(dirname "$0")/common.sh"
istioctl create-remote-secret --context c1 --name cluster1 | k2 apply -f -
istioctl create-remote-secret --context c2 --name cluster2 | k1 apply -f -
