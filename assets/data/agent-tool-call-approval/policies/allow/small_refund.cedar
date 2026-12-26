// 소액 환불: 상담과 책임자, 한 번에 1원~5만 원
permit (
  principal is AgentCore::IamEntity,
  action == AgentCore::Action::"shop___issue_refund",
  resource == AgentCore::Gateway::"GATEWAY_ARN"
) when {
  ["CS_ROLE", "MANAGER_ROLE"].contains(principal.id) &&
  context.input.amountKrw >= 1 && context.input.amountKrw <= 50000
};
