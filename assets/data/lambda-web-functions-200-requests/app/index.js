// 같은 파일을 Web Functions와 이벤트 함수(Lambda Web Adapter)에 그대로 올린다.
import express from 'express';
import { createPublicKey, pbkdf2, pbkdf2Sync, randomUUID, verify } from 'node:crypto';
import { readFile, rm, writeFile } from 'node:fs/promises';
import { setTimeout as wait } from 'node:timers/promises';
import { promisify } from 'node:util';

const ENV_ID = randomUUID().slice(0, 8);            // 실행 환경마다 한 번 정해지는 이름표
const VERSION = process.env.APP_VERSION ?? 'local';
const KEY = createPublicKey({ key: Buffer.from(process.env.APP_PUBLIC_KEY, 'base64'), format: 'der', type: 'spki' });
let served = 0, open = 0;

// 앱 수준 인증: 서명한 토큰의 주인만 통과시킨다. 앱에는 공개 키만 있다.
function auth(req, res, next) {
  try {
    const token = req.get('x-app-token') ?? req.get('authorization')?.replace(/^Bearer /, '');
    const [body, sig] = token.split('.');
    if (!verify(null, Buffer.from(body), KEY, Buffer.from(sig, 'base64url'))) throw new Error('signature');
    const claims = JSON.parse(Buffer.from(body, 'base64url'));
    if (!(claims.exp > Date.now() / 1000)) throw new Error('expired');
    req.user = claims.sub;
    next();
  } catch { res.status(401).json({ error: 'unauthorized' }); }
}

const app = express();
app.disable('x-powered-by');
app.use((req, res, next) => {
  res.set({ 'cache-control': 'no-store', 'x-env': ENV_ID, 'x-version': VERSION });
  next();
});
app.get('/', (req, res) => res.json({ ok: true }));  // 어댑터의 준비 확인용. 정보를 담지 않는다.
app.use(auth);
app.use((req, res, next) => { req.nth = ++served; open++; res.on('close', () => { open--; }); next(); });

const info = (req, extra) => ({ env: ENV_ID, version: VERSION, nth: req.nth, open, asked: req.user, ...extra });
const ms = (req, max) => Math.min(Math.max(Number(req.query.ms) || 0, 0), max);

// 1. 짧은 요청: DB 응답을 기다리는 일을 흉내 낸다.
app.get('/work', async (req, res) => { await wait(ms(req, 5000)); res.json(info(req)); });

// 2. 오래 열린 연결(SSE): 2초마다 한 줄씩 보낸다.
app.get('/stream', async (req, res) => {
  const end = Date.now() + Math.min(Number(req.query.seconds) || 10, 100) * 1000;
  res.set('content-type', 'text/event-stream').flushHeaders();
  while (!res.closed) {
    res.write(`data: ${JSON.stringify(info(req, { at: Date.now() }))}\n\n`);
    if (Date.now() + 2000 > end) break;
    await wait(2000);
  }
  res.end();
});

// 3. 전역 변수: 고치기 전과 고친 뒤
let currentUser;                                     // 모든 요청이 함께 쓰는 자리
app.get('/me/leaky', async (req, res) => {
  currentUser = req.user;
  await wait(ms(req, 5000));                         // 이 사이에 다른 요청이 currentUser를 덮어쓴다
  res.json(info(req, { answered: currentUser }));
});
app.get('/me/fixed', async (req, res) => {
  const user = req.user;                             // 이 요청만 쓰는 자리
  await wait(ms(req, 5000));
  res.json(info(req, { answered: user }));
});

// 4. /tmp의 파일도 함께 쓴다.
const viaFile = path => async (req, res) => {
  const file = path();
  await writeFile(file, req.user);
  await wait(ms(req, 5000));
  res.json(info(req, { answered: await readFile(file, 'utf8') }));
  if (!file.endsWith('report.txt')) await rm(file, { force: true });
};
app.get('/file/leaky', viaFile(() => '/tmp/report.txt'));
app.get('/file/fixed', viaFile(() => `/tmp/report-${randomUUID()}`));

// 5. CPU를 많이 쓰는 요청: 멈춰 세우는 코드와 다른 스레드로 넘기는 코드
const ROUNDS = 100_000;
app.get('/cpu/sync', (req, res) => { pbkdf2Sync('pw', 'salt', ROUNDS, 64, 'sha512'); res.json(info(req)); });
app.get('/cpu/async', async (req, res) => { await promisify(pbkdf2)('pw', 'salt', ROUNDS, 64, 'sha512'); res.json(info(req)); });

process.on('SIGTERM', () => process.exit(0));        // 정리할 시간은 1초뿐이다.

// Web Functions로 옮기며 바뀐 곳: 받을 주소를 AWS_LAMBDA_HTTP_ENDPOINT에서 읽는다.
// 이 값이 없으면 같은 컴퓨터에서만 받는다. Lambda Web Adapter도 127.0.0.1로 요청을 넘긴다.
const [host, port] = (process.env.AWS_LAMBDA_HTTP_ENDPOINT ?? `127.0.0.1:${process.env.PORT ?? 8080}`).split(':');
app.listen(Number(port), host, () => console.log(JSON.stringify({ msg: 'listening', env: ENV_ID, version: VERSION })));
