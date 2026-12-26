// Managed Instances를 먼저 부르고, 자리가 없다는 답(429)일 때만 일반 Lambda로 넘긴다.
import { LambdaClient, InvokeCommand } from '@aws-sdk/client-lambda';
import { NodeHttpHandler } from '@smithy/node-http-handler';
import { Agent } from 'node:https';
import { setTimeout as sleep } from 'node:timers/promises';

export const client = new LambdaClient({
  maxAttempts: 1,   // SDK는 429를 스스로 다시 시도한다. 끄지 않으면 넘기는 시점을 정할 수 없다
  requestHandler: new NodeHttpHandler({ httpsAgent: new Agent({ keepAlive: true, maxSockets: 600 }) }),
});

export async function invoke(FunctionName, event, extra = {}) {
  const out = await client.send(new InvokeCommand({ FunctionName, Payload: JSON.stringify(event), ...extra }));
  const body = JSON.parse(Buffer.from(out.Payload).toString());
  if (out.FunctionError) throw Object.assign(new Error(body.errorMessage), { name: 'FunctionError' });
  return { body, log: out.LogResult && Buffer.from(out.LogResult, 'base64').toString() };
}

export async function invokeWithFallback(managed, standard, event, { retries = 3, jitterMs = 100 } = {}) {
  for (let attempt = 0; attempt <= retries; attempt++) {
    try { return { via: 'managed', attempt, ...await invoke(managed, event) }; }
    catch (e) {
      if (e.name !== 'TooManyRequestsException') throw e;   // 429만 넘긴다. 실행됐을 수도 있는 오류는 넘기지 않는다
      if (attempt === retries && !standard) throw e;        // 넘길 곳이 없으면 실패로 돌려준다
      if (attempt < retries) await sleep(Math.random() * jitterMs);
    }
  }
  return { via: 'standard', attempt: retries + 1, ...await invoke(standard, event) };
}
