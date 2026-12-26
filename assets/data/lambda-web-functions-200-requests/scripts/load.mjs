#!/usr/bin/env node
// 연결을 먼저 모두 열어 두고, 준비되면 한꺼번에 요청을 보낸다. 응답을 한 줄에 하나씩(JSONL) 적는다.
// 사용법: WORKDIR=... load.mjs <사이트> <경로> <동시 요청 수> [--users N] [--label 이름] [--rounds N] [--gap ms]
// 경로는 쉼표로 여러 개를 섞을 수 있다: '/cpu/sync*40,/work?ms=0*10@500'  (*개수, @보내는 시각 ms)
import { createPrivateKey, sign } from 'node:crypto';
import { readFileSync } from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import tls from 'node:tls';
import { parseArgs } from 'node:util';

const { values: o, positionals: [site, spec, count] } = parseArgs({ allowPositionals: true, options: {
  users: { type: 'string' }, label: { type: 'string', default: '' }, rounds: { type: 'string', default: '1' }, gap: { type: 'string', default: '0' } } });
const u = new URL(site), secure = u.protocol === 'https:', port = Number(u.port) || (secure ? 443 : 80);
const plan = spec.split(',').flatMap(s => { const [, path, n, at] = s.match(/^(.*?)(?:\*(\d+))?(?:@(\d+))?$/); return Array(Number(n ?? count)).fill({ path, at: Number(at ?? 0) }); });
if (plan.length > 200) throw new Error('동시 요청은 200개까지만 보냅니다');   // 계정의 다른 함수를 위한 상한
const key = createPrivateKey(readFileSync(`${process.env.WORKDIR}/key.pem`)), users = Number(o.users ?? plan.length);
const token = user => { const b = Buffer.from(JSON.stringify({ sub: user, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url'); return `${b}.${sign(null, Buffer.from(b), key).toString('base64url')}`; };
process.stdout.on('error', e => { if (e.code === 'EPIPE') process.exit(0); throw e; });   // head로 앞부분만 볼 때
const sleep = ms => new Promise(r => setTimeout(r, ms));
const connect = () => new Promise((ok, no) => { const s = secure ? tls.connect({ host: u.hostname, port, servername: u.hostname, ALPNProtocols: ['http/1.1'] }) : net.connect(port, u.hostname); s.once(secure ? 'secureConnect' : 'connect', () => ok(s)); s.once('error', no); });

for (let round = 1; round <= Number(o.rounds); round++) {
  const sockets = await Promise.all(plan.map(connect)), t0 = Date.now();
  await Promise.all(plan.map(async ({ path, at }, i) => {
    const user = `user-${String(i % users + 1).padStart(3, '0')}`, headers = { host: u.host, 'x-app-token': token(user) };
    if (at) await sleep(at);
    const sent = Date.now(), r = { label: o.label, round, i, path, user, t0, sent_ms: sent - t0 };
    await new Promise(done => {
      const req = http.request({ path, headers, createConnection: () => sockets[i] }, res => {
        r.first_ms = Date.now() - sent; r.status = res.statusCode; r.env = res.headers['x-env']; r.version = res.headers['x-version'];
        r.request_id = res.headers['lambda-web-request-id'] ?? res.headers['x-amzn-requestid']; r.error_type = res.headers['lambda-web-error-type'];
        let body = ''; res.setEncoding('utf8'); res.on('data', c => { body += c; });
        const end = why => { if (r.end_ms !== undefined) return; r.end_ms = Date.now() - sent; if (why) r.cut = why;
          const events = body.split('\n').filter(l => l.startsWith('data: ')); if (events.length) r.events = events.length;
          try { const j = JSON.parse(events[0]?.slice(6) ?? body); Object.assign(r, { nth: j.nth, open: j.open, asked: j.asked, answered: j.answered }); } catch { r.body = body.slice(0, 200); } done(); };
        res.on('end', () => end()); res.on('error', e => end(e.message)); res.on('close', () => end('closed'));
      });
      req.on('error', e => { if (r.end_ms === undefined) { r.end_ms = Date.now() - sent; r.error = e.message; } done(); }); req.end();
    });
    sockets[i].destroy(); console.log(JSON.stringify(r));
  }));
  if (round < Number(o.rounds)) await sleep(Number(o.gap));
}
