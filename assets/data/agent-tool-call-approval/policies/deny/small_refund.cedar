// 소액 환불 금지: 조회 역할이거나 금액이 범위 밖
forbid (
  principal is AgentCore::IamEntity,
  action == AgentCore::Action::"shop___issue_refund",
  resource == AgentCore::Gateway::"GATEWAY_ARN"
) when {
  principal.id == "READONLY_ROLE" ||
  context.input.amountKrw < 1 || context.input.amountKrw > 50000
};
