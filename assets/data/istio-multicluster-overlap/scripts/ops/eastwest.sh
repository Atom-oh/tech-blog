#!/usr/bin/env bash
# eastwest.sh NETWORK LB_NAME SUBNETS SECURITY_GROUP
# samples/multicluster/gen-eastwest-gateway.sh output with three changes:
#   internal NLB with our subnets and security group (never 0.0.0.0/0), and only port 15443.
cat <<YAML
apiVersion: install.istio.io/v1alpha1
kind: IstioOperator
metadata:
  name: eastwest
spec:
  profile: empty
  components:
    ingressGateways:
      - name: istio-eastwestgateway
        enabled: true
        label:
          istio: eastwestgateway
          app: istio-eastwestgateway
          topology.istio.io/network: $1
        k8s:
          env:
            - name: ISTIO_META_REQUESTED_NETWORK_VIEW
              value: $1
          serviceAnnotations:
            service.beta.kubernetes.io/aws-load-balancer-type: external
            service.beta.kubernetes.io/aws-load-balancer-scheme: internal
            service.beta.kubernetes.io/aws-load-balancer-nlb-target-type: ip
            service.beta.kubernetes.io/aws-load-balancer-name: $2
            service.beta.kubernetes.io/aws-load-balancer-subnets: "$3"
            service.beta.kubernetes.io/aws-load-balancer-security-groups: $4
            service.beta.kubernetes.io/aws-load-balancer-manage-backend-security-group-rules: "true"
          service:
            ports:
              - name: tls
                port: 15443
                targetPort: 15443
  values:
    gateways:
      istio-ingressgateway:
        injectionTemplate: gateway
    global:
      network: $1
YAML
