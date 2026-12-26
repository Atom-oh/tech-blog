// 일반 Lambda와 Managed Instances에 똑같이 올리는 함수. 외부 의존성 없음.
const { createHash, randomUUID } = require('node:crypto');
const { setTimeout: sleep } = require('node:timers/promises');
const fs = require('node:fs');

const block = Buffer.alloc(65536, 1);
const worker = randomUUID().slice(0, 8);   // 초기화가 worker thread마다 한 번씩 실행된다
let inflight = 0;                          // 이 worker가 지금 처리 중인 요청 수
let currentUser = null;                    // leak 모드에서만 쓰는, 일부러 잘못 만든 전역 변수

// 실행 환경의 이름표. /tmp는 한 실행 환경의 모든 요청이 함께 쓰므로 먼저 만든 쪽의 값을 읽는다.
const mine = `/tmp/env-${worker}`;
fs.writeFileSync(mine, worker);
try { fs.linkSync(mine, '/tmp/env-id'); } catch (e) { if (e.code !== 'EEXIST') throw e; }
const env = fs.readFileSync('/tmp/env-id', 'utf8');
const cpuPart = (/CPU part\s*:\s*(\S+)/.exec(fs.readFileSync('/proc/cpuinfo', 'utf8')) || [])[1];

exports.handler = async (event) => {
  if (event.mode === 'leak') {             // 전: 요청의 값을 전역 변수에 둔다
    currentUser = event.user;
    await sleep(event.waitMs);
    return { asked: event.user, got: currentUser };
  }
  if (event.mode === 'safe') {             // 후: 요청의 값을 handler 안에 둔다
    const user = event.user;
    await sleep(event.waitMs);
    return { asked: event.user, got: user };
  }
  const start = Date.now(), t0 = performance.now(), seen = ++inflight;
  try {
    for (let i = 0; i < event.rounds; i++) createHash('sha256').update(block).digest();  // 정해진 양의 계산
    const cpuMs = performance.now() - t0;
    await sleep(event.waitMs);             // DB나 다른 API를 기다리는 시간을 흉내 낸다
    return { env, worker, cpuPart, seen, start, cpuMs: +cpuMs.toFixed(2), durMs: +(performance.now() - t0).toFixed(2) };
  } finally { inflight--; }
};
