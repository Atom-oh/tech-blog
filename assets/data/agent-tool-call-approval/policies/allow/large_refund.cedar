// 고액 환불: 책임자만, 50,001원~50만 원
permit (
  principal is AgentCore::IamEntity,
  action == AgentCore::Action::"shop___issue_large_refund",
  resource == AgentCore::Gateway::"GATEWAY_ARN"
) when {
  principal.id == "MANAGER_ROLE" &&
  context.input.amountKrw >= 50001 && context.input.amountKrw <= 500000
};
