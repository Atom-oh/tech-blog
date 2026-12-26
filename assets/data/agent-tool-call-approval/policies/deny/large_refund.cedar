// 고액 환불 금지: 책임자가 아니거나 금액이 범위 밖
forbid (
  principal is AgentCore::IamEntity,
  action == AgentCore::Action::"shop___issue_large_refund",
  resource == AgentCore::Gateway::"GATEWAY_ARN"
) when {
  principal.id != "MANAGER_ROLE" ||
  context.input.amountKrw < 50001 || context.input.amountKrw > 500000
};
