#!/usr/bin/env bash
# Each cluster's private API endpoint, reachable from the OTHER VPC under its unchanged DNS name:
# resource gateway (provider VPC) + resource configuration + resource VPC endpoint (consumer VPC).
source "$(dirname "$0")/env.sh"
fresh SG_RGW1 SG_RGW2 SG_EP1 SG_EP2 RGW1 RGW2 RC_API1 VPCE_API1 RC_API2 VPCE_API2
bind

save SG_RGW1 "$(new_sg "$V1" "$P-rgw1" "resource gateway in VPC1")"
save SG_RGW2 "$(new_sg "$V2" "$P-rgw2" "resource gateway in VPC2")"
save SG_EP1 "$(new_sg "$V1" "$P-ep1" "resource endpoints in VPC1")"
save SG_EP2 "$(new_sg "$V2" "$P-ep2" "resource endpoints in VPC2")"
allow_from_sg "$CSG1" 443 "$SG_RGW1"          # cluster 1 API accepts its resource gateway
allow_from_sg "$CSG2" 443 "$SG_RGW2"
allow_from_sg "$SG_EP1" 443 "$CSG1"           # cluster 1 pods (istiod) reach the endpoint for API 2
allow_from_sg "$SG_EP2" 443 "$CSG2"           # cluster 2 pods (istiod) reach the endpoint for API 1
allow_from_sg "$SG_EP2" 443 "$SG_OPS"         # ops instance reaches API 1

save RGW1 "$(aws vpc-lattice create-resource-gateway --name "$P-rgw1" --vpc-identifier "$V1" --subnet-ids "$S1_1" "$S1_2" \
  --security-group-ids "$SG_RGW1" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
save RGW2 "$(aws vpc-lattice create-resource-gateway --name "$P-rgw2" --vpc-identifier "$V2" --subnet-ids "$S2_1" "$S2_2" \
  --security-group-ids "$SG_RGW2" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
for g in "$RGW1" "$RGW2"; do
  until [[ $(aws vpc-lattice get-resource-gateway --resource-gateway-identifier "$g" --query status --output text) == ACTIVE ]]; do sleep 5; done
done

"$(dirname "$0")/expose.sh" "$P-api1" "$RGW1" "$EP1" 443 "$V2" "$SG_EP2" "$S2_1" "$S2_2" RC_API1 VPCE_API1
"$(dirname "$0")/expose.sh" "$P-api2" "$RGW2" "$EP2" 443 "$V1" "$SG_EP1" "$S1_1" "$S1_2" RC_API2 VPCE_API2
