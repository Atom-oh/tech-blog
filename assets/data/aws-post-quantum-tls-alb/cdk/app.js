// 리스너에 sslPolicy를 적지 않았을 때 CDK가 무엇을 만드는지 확인한다.
const { App, Stack, LegacyStackSynthesizer, CfnParameter } = require('aws-cdk-lib');
const ec2 = require('aws-cdk-lib/aws-ec2');
const elbv2 = require('aws-cdk-lib/aws-elasticloadbalancingv2');
const app = new App();
const stack = new Stack(app, 'pqc-tls-post-cdk', {
  synthesizer: new LegacyStackSynthesizer(), tags: { Project: 'pqc-tls-post' },
});
const param = (id) => new CfnParameter(stack, id).valueAsString;
const alb = elbv2.ApplicationLoadBalancer.fromApplicationLoadBalancerAttributes(stack, 'Alb', {
  loadBalancerArn: param('AlbArn'), securityGroupId: param('AlbSg'),
  securityGroupAllowsAllOutbound: true,
});
new elbv2.ApplicationListener(stack, 'Listener', {
  loadBalancer: alb,
  port: 9443,
  protocol: elbv2.ApplicationProtocol.HTTPS,
  certificates: [elbv2.ListenerCertificate.fromArn(param('CertArn'))],
  open: false, // 기본값 true는 보안 그룹에 0.0.0.0/0 ingress를 추가한다.
  defaultAction: elbv2.ListenerAction.fixedResponse(200, { messageBody: 'cdk-default\n' }),
});
app.synth();
