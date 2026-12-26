#!/usr/bin/env node
// 시험용 토큰 하나를 만든다: WORKDIR=... token.mjs <사용자>
import { createPrivateKey, sign } from 'node:crypto';
import { readFileSync } from 'node:fs';
const body = Buffer.from(JSON.stringify({ sub: process.argv[2] ?? 'user-001', exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url');
console.log(`${body}.${sign(null, Buffer.from(body), createPrivateKey(readFileSync(`${process.env.WORKDIR}/key.pem`))).toString('base64url')}`);
