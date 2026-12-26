// 고객 정보 내보내기 금지: 누구든
forbid (
  principal is AgentCore::IamEntity,
  action == AgentCore::Action::"shop___export_customers",
  resource == AgentCore::Gateway::"GATEWAY_ARN"
);
