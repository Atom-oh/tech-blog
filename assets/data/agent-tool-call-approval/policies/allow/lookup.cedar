// 주문 조회: 세 역할 모두
permit (
  principal is AgentCore::IamEntity,
  action == AgentCore::Action::"shop___get_order",
  resource == AgentCore::Gateway::"GATEWAY_ARN"
) when {
  ["CS_ROLE", "MANAGER_ROLE", "READONLY_ROLE"].contains(principal.id)
};
