// 정해 둔 도착 시각표로 요청을 보내고 요청마다 한 줄씩 적는다.
//   node load.mjs matrix <출력> [구간 초] [반복]     사용률 네 단계 × 세 함수
//   node load.mjs cpu    <출력> [구간 초] [반복]     계산이 많은 요청
//   node load.mjs burst  <출력> [구간 초] [반복]     갑자기 몰릴 때 네 가지 대처
//   node load.mjs steady <출력> <초> <동시 실행>      한 가지 부하를 Managed Instances에만
//   node load.mjs shared <출력>                       전역 변수 전과 후
import fs from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';
import { monitorEventLoopDelay } from 'node:perf_hooks';
import { invoke, invokeWithFallback, client } from './invoke-with-fallback.mjs';

const [, , mode, outFile, a3, a4] = process.argv;
const M = 're-24-managed:$LATEST.PUBLISHED', S = 're-24-standard', S5 = 're-24-standard-512';
const SLOTS = Number(process.env.TOTAL_SLOTS || 48);
const IO = { rounds: 100, waitMs: 195 }, CPU = { rounds: 1200, waitMs: 140 };
const out = fs.createWriteStream(outFile, { flags: 'a' });
const lag = monitorEventLoopDelay({ resolution: 5 }); lag.enable();

let seed = 24;                                      // 같은 시각표를 다시 만들 수 있게 씨앗을 고정
const rnd = () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const arrivals = (seconds, rate) => { const ts = []; for (let t = 0; ;) { const r = rate(t / 1000); t += -Math.log(1 - rnd()) / r * 1000; if (t >= seconds * 1000) return ts; ts.push(t); } };
const shuffle = (x) => { for (let i = x.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [x[i], x[j]] = [x[j], x[i]]; } return x; };
const report = (log) => { const m = /Billed Duration: (\d+) ms/.exec(log || ''), i = /Init Duration: ([\d.]+) ms/.exec(log || ''); return { billed: m && +m[1], init: i ? +i[1] : 0 }; };

let standardBusy = 0;
async function standard(fn, ev) {                   // 계정의 동시 실행 여유를 지키려고 클라이언트에서 막는다
  if (standardBusy >= 250) throw Object.assign(new Error('client cap'), { name: 'ClientCap' });
  standardBusy++; try { return await invoke(fn, ev, { LogType: 'Tail' }); } finally { standardBusy--; }
}
async function one(meta, call) {
  const t = Date.now(), t0 = performance.now(); let r;
  try { const x = await call(); const b = x.body; r = { ok: 1, via: x.via, attempt: x.attempt, env: b.env, worker: b.worker, part: b.cpuPart, seen: b.seen, start: b.start, dur: b.durMs, cpu: b.cpuMs, ...report(x.log) }; }
  catch (e) { r = { ok: 0, err: e.name, status: e.$metadata?.httpStatusCode, msg: String(e.message).slice(0, 80) }; }
  out.write(JSON.stringify({ ...meta, t, lat: +(performance.now() - t0).toFixed(1), ...r }) + '\n');
}
async function run(meta, seconds, rate, fire) {
  const ts = arrivals(seconds, rate), begin = Date.now() + 500, pending = []; lag.reset();
  for (const at of ts) { const wait = begin + at - Date.now(); if (wait > 1) await sleep(wait); for (const p of fire()) pending.push(p); }
  await Promise.all(pending);
  const w = { type: 'window', ...meta, begin, end: begin + seconds * 1000, planned: ts.length, lagP99: +(lag.percentile(99) / 1e6).toFixed(1) };
  out.write(JSON.stringify(w) + '\n'); console.log(new Date().toISOString(), JSON.stringify(w));
}
const warm = async (ev, n) => { for (let i = 0; i < 2; i++) await Promise.allSettled([M, S, S5].flatMap(f => Array.from({ length: f === M ? 6 : n }, () => invoke(f, ev)))); };

if (mode === 'matrix' || mode === 'cpu') {
  const seconds = +a3 || 60, reps = +a4 || 3, ev = mode === 'cpu' ? CPU : IO, levels = mode === 'cpu' ? [5, 13, 30] : [5, 13, 30, 60];
  for (let rep = 1; rep <= reps; rep++) for (const level of shuffle([...levels])) {
    const busy = SLOTS * level / 100; await warm(ev, Math.ceil(busy * 1.6)); await sleep(5000);
    const meta = { mode, level, rep };
    await run(meta, seconds, () => busy / 0.2, () => shuffle([
      () => one({ ...meta, arm: 'managed' }, () => invoke(M, ev)),
      () => one({ ...meta, arm: 'standard' }, () => standard(S, ev)),
      () => one({ ...meta, arm: 'standard512' }, () => standard(S5, ev))]).map(f => f()));
    await sleep(5000);
  }
} else if (mode === 'burst') {
  const seconds = +a3 || 60, reps = +a4 || 3;
  const rate = (s) => (s % 30 >= 10 && s % 30 < 20 ? 400 : 72);      // 30초마다 10초씩 동시 약 80개(자리는 48개)
  const policies = {
    'retry0-spill': () => invokeWithFallback(M, S, IO, { retries: 0 }), 'retry3-spill': () => invokeWithFallback(M, S, IO, { retries: 3 }),
    'retry3-fail': () => invokeWithFallback(M, null, IO, { retries: 3 }), 'standard-only': () => standard(S, IO) };
  for (let rep = 1; rep <= reps; rep++) for (const policy of shuffle(Object.keys(policies))) {
    const meta = { mode, policy, rep }; await warm(IO, 5); await sleep(5000);
    await run(meta, seconds, rate, () => [one(meta, policies[policy])]); await sleep(5000);
  }
} else if (mode === 'steady') {
  const meta = { mode, level: +a4 }; await run(meta, +a3, () => +a4 / 0.2, () => [one({ ...meta, arm: 'managed' }, () => invoke(M, IO))]);
} else if (mode === 'shared') {
  for (const fn of [S, M]) for (const m of ['leak', 'safe']) {
    let wrong = 0; const rs = [];
    for (let k = 0; k < 10; k++) rs.push(...await Promise.all(Array.from({ length: 20 }, (_, i) => invoke(fn, { mode: m, user: `user-${k}-${i}`, waitMs: 50 }).catch(e => ({ body: { err: e.name } })))));
    const done = rs.filter(r => !r.body.err); wrong = done.filter(r => r.body.asked !== r.body.got).length;
    const line = { type: 'shared', fn, mode: m, calls: rs.length, answered: done.length, wrong, example: done.find(r => r.body.asked !== r.body.got)?.body };
    out.write(JSON.stringify(line) + '\n'); console.log(JSON.stringify(line));
  }
}
out.end(); client.destroy();
