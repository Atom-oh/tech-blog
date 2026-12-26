// 일단 모두 허용하고, 아래 파일들로 금지할 것을 적는다 (비교용. 권하지 않음)
permit (
  principal is AgentCore::IamEntity,
  action,
  resource == AgentCore::Gateway::"GATEWAY_ARN"
);
