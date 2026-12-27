// 실행용 프로그램. verus! { } 바깥이라 증명 대상이 아니고, 증명한 pages.rs를 그대로 부른다.
mod pages;
mod spec;
use pages::Pages;
use std::{env, process::exit, time::Instant};

// ---- 난수(SplitMix64). 시드가 같으면 결과도 같다 ----
struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E3779B97F4A7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: usize) -> usize { (self.next() % n as u64) as usize }
}

#[derive(Clone, Copy, Debug)]
enum Op { Alloc(usize, usize), Release(usize, usize), Destroy(usize), Write(usize, usize, usize, u64), Read(usize, usize, usize) }

// ---- 채점표: spec.rs를 보지 않고 따로 쓴 단순한 모형. VM마다 자기 내용의 사본을 갖는다 ----
struct Judge { vms: Vec<Vec<Option<Vec<u64>>>>, pages: usize, words: usize, used: usize }
impl Judge {
    fn new(vms: usize, slots: usize, pages: usize, words: usize) -> Self {
        Judge { vms: vec![vec![None; slots]; vms], pages, words, used: 0 }
    }
    // 동작 하나를 양쪽에 시키고, 답과 모든 VM이 보는 내용을 견준다
    fn step(&mut self, real: &mut Pages, op: Op) -> Result<(), String> {
        let same = |a: String, b: String| if a == b { Ok(()) } else { Err(format!("{op:?}: 답 {a}, 정답 {b}")) };
        match op {
            Op::Alloc(v, s) => {
                let ok = self.vms[v][s].is_none() && self.used < self.pages;
                if ok { self.vms[v][s] = Some(vec![0; self.words]); self.used += 1; }
                same(real.alloc(v, s).to_string(), ok.to_string())?;
            }
            Op::Release(v, s) => {
                let ok = self.vms[v][s].take().is_some();
                if ok { self.used -= 1; }
                same(real.release(v, s).to_string(), ok.to_string())?;
            }
            Op::Destroy(v) => {
                for s in &mut self.vms[v] { if s.take().is_some() { self.used -= 1; } }
                real.destroy(v);
            }
            Op::Write(v, s, o, x) => {
                let ok = self.vms[v][s].is_some();
                if let Some(p) = &mut self.vms[v][s] { p[o] = x; }
                same(real.write(v, s, o, x).to_string(), ok.to_string())?;
            }
            Op::Read(v, s, o) => {
                let want = self.vms[v][s].as_ref().map(|p| p[o]);
                let got = real.read(v, s, o);
                if got != want { return Err(format!("{op:?}: 읽은 값 {got:x?}, 정답 {want:x?}")); }
            }
        }
        self.audit(real).map_err(|e| format!("{op:?} 뒤에 {e}"))
    }
    fn audit(&self, real: &Pages) -> Result<(), String> {
        let mut holder: Vec<Option<(usize, usize)>> = vec![None; self.pages];
        for (v, slots) in self.vms.iter().enumerate() {
            for (s, want) in slots.iter().enumerate() {
                match (real.table[v][s], want) {
                    (None, None) => {}
                    (Some(p), Some(w)) => {
                        if let Some((v1, s1)) = holder[p] {
                            return Err(format!("페이지 {p}의 주인이 둘: VM {v1} 자리 {s1}, VM {v} 자리 {s}"));
                        }
                        holder[p] = Some((v, s));
                        if real.mem[p] != *w { return Err(format!("VM {v} 자리 {s}의 내용이 다름: {:x?}, 정답 {w:x?}", real.mem[p])); }
                    }
                    (got, _) => return Err(format!("VM {v} 자리 {s}: 페이지 {got:?}, 정답은 {}", if want.is_some() { "있음" } else { "없음" })),
                }
            }
        }
        Ok(())
    }
}

// ---- 무작위 시험 ----
const EDGE_VALUES: [u64; 7] = [0, 1, u64::MAX, 1 << 31, 1 << 32, 1 << 63, 0xFFFF_FFFF];

fn fuzz(kind: &str, seed: u64, ops: u64) -> Option<(u64, String)> {
    let edge = kind == "edge";
    let len = if kind == "long" { 5000 } else { 200 }; // 이만큼 움직이면 새 판으로 다시 시작
    let mut r = Rng(seed.wrapping_mul(0x1000_0001) ^ if edge { 0xED6E } else { 0 });
    let mut done = 0;
    while done < ops {
        let (vms, slots, pages, words) = if kind == "uniform32" { (4, 4, 12, 32) }
            else if !edge { (4, 4, 12, 8) }
            else if r.below(1000) == 0 { (255 + r.below(3), 2, 12, 2) }
            else { (1 + r.below(4), 1 + r.below(4), 1 + r.below(12), 1 + r.below(8)) };
        let mut real = Pages::new(vms, slots, pages, words);
        let mut judge = Judge::new(vms, slots, pages, words);
        for _ in 0..len {
            // 경계 시험은 절반을 처음이나 끝 번호에서 고른다
            let mut pick = |r: &mut Rng, n: usize| if edge && r.below(2) == 0 { [0, n - 1][r.below(2)] } else { r.below(n) };
            let (v, s, o) = (pick(&mut r, vms), pick(&mut r, slots), pick(&mut r, words));
            let x = if edge && r.below(2) == 0 { EDGE_VALUES[r.below(7)] } else { r.next() };
            let op = match r.below(100) {
                0..=29 => Op::Alloc(v, s),
                30..=59 => Op::Write(v, s, o, x),
                60..=79 => Op::Read(v, s, o),
                80..=96 => Op::Release(v, s),
                _ => Op::Destroy(v),
            };
            done += 1;
            if let Err(e) = judge.step(&mut real, op) { return Some((done, e)); }
        }
    }
    None
}

// ---- 결함마다 미리 정한 재현 순서 ----
fn witness(n: usize) -> Result<(), String> {
    use Op::*;
    let (mut size, mut ops) = ((2, 2, 2, 4), vec![]);
    match n {
        1 => ops = vec![Alloc(0, 0), Write(0, 0, 0, 7), Release(0, 0), Alloc(1, 0)],
        2 => ops = vec![Alloc(0, 0), Write(0, 0, 3, 7), Release(0, 0), Alloc(1, 0)],
        3 => ops = vec![Alloc(0, 0), Write(0, 0, 0, 7), Alloc(0, 0)],
        4 => ops = vec![Alloc(0, 1), Destroy(0)],
        5 => ops = vec![Alloc(0, 0), Write(0, 0, 0, 7), Release(0, 0), Alloc(1, 0), Write(1, 1, 0, 0), Read(0, 0, 0)],
        6 => ops = vec![Alloc(0, 0), Release(0, 0), Alloc(0, 0), Write(0, 0, 0, 7), Release(0, 0), Alloc(1, 0)],
        7 => ops = vec![Alloc(0, 0), Write(0, 0, 0, 7 << 32), Release(0, 0), Alloc(1, 0)],
        8 => { size = (256, 1, 2, 4); ops = vec![Alloc(255, 0), Alloc(0, 0)]; }
        9 => {
            ops.push(Alloc(0, 0));
            for _ in 0..256 { ops.push(Write(0, 0, 0, 7)); }
            ops.extend([Release(0, 0), Alloc(1, 0)]);
        }
        10 => ops = vec![Alloc(0, 0), Alloc(0, 1), Alloc(1, 0), Write(0, 0, 0, 7), Alloc(1, 1), Release(0, 0), Alloc(1, 0)],
        _ => return Err("1부터 10까지".into()),
    }
    if n == 10 { size = (2, 2, 2, 4); }
    let (mut real, mut judge) = (Pages::new(size.0, size.1, size.2, size.3), Judge::new(size.0, size.1, size.2, size.3));
    for op in ops { judge.step(&mut real, op)?; }
    Ok(())
}

// ---- 증명을 통과했는데 새는 경우 ----
// VM 0이 비밀을 쓰고 돌려준 페이지를 VM 1이 받아서 읽는다
fn peek() {
    let mut m = Pages::new(2, 1, 1, 32);
    m.alloc(0, 0);
    for (i, c) in "VM0-secret-key-0123456789-abcdef".bytes().enumerate() { m.write(0, 0, i, c as u64); }
    m.release(0, 0);
    let ok = m.alloc(1, 0);
    let text: String = (0..32).map(|i| match m.read(1, 0, i) { Some(0) => '.', Some(c) => c as u8 as char, None => '-' }).collect();
    println!("VM 1이 새 페이지를 받음: {ok}\nVM 1이 읽은 내용: {text}");
}

// 시간: VM 0이 256페이지에 썼는지(비밀 1비트)를, 정리에 걸린 시간만 보고 맞힌다
fn timing(seed: u64) {
    const N: usize = 256;
    let (mut r, mut m) = (Rng(seed), Pages::new(1, N, N, 512));
    let mut round = |r: &mut Rng| {
        let secret = r.below(2) == 1;
        for s in 0..N { m.alloc(0, s); }
        if secret { for s in 0..N { m.write(0, s, 0, 7); } }
        let t = Instant::now();
        m.destroy(0);
        (secret, t.elapsed().as_nanos() as u64)
    };
    let median = |mut v: Vec<u64>| { v.sort(); v[v.len() / 2] };
    let split = |d: &[(bool, u64)], b: bool| d.iter().filter(|x| x.0 == b).map(|x| x.1).collect::<Vec<_>>();
    let learn: Vec<_> = (0..1000).map(|_| round(&mut r)).collect();
    let (no, yes) = (median(split(&learn, false)), median(split(&learn, true)));
    let (cut, slow_means_yes) = ((no + yes) / 2, yes > no);
    let test: Vec<_> = (0..1000).map(|_| round(&mut r)).collect();
    let hit = test.iter().filter(|(b, t)| ((*t > cut) == slow_means_yes) == *b).count();
    println!("seed={seed} 안 씀={:.1}us 씀={:.1}us 맞힘={hit}/1000", no as f64 / 1e3, yes as f64 / 1e3);
}

// 창고 잔량: VM 0이 마지막 페이지를 쥐거나 놓아서, VM 1에게 글자를 보낸다. 서로의 내용은 읽지 않는다
fn stock(text: &str) {
    let mut m = Pages::new(2, 1, 1, 8);
    let mut got = vec![];
    for c in text.bytes() {
        let mut out = 0u8;
        for bit in (0..8).rev() {
            if c >> bit & 1 == 1 { m.alloc(0, 0); }
            let refused = !m.alloc(1, 0);
            out = out << 1 | refused as u8;
            m.release(1, 0);
            m.release(0, 0);
        }
        got.push(out);
    }
    println!("VM 0이 보낸 글자: {text}\nVM 1이 받은 글자: {}", String::from_utf8_lossy(&got));
}

// 돌려준 페이지가 다시 쓰이는가
fn reuse() {
    let mut m = Pages::new(1, 1, 2, 8);
    let ok: Vec<bool> = (0..4).map(|_| { let ok = m.alloc(0, 0); m.release(0, 0); ok }).collect();
    println!("페이지 2개로 받고 돌려주기를 4번: {ok:?}");
}

fn main() {
    let a: Vec<String> = env::args().collect();
    let num = |i: usize| a.get(i).and_then(|x| x.parse::<u64>().ok()).unwrap_or_else(|| { eprintln!("숫자가 필요합니다"); exit(2) });
    match a.get(1).map(String::as_str) {
        Some(k @ ("uniform" | "uniform32" | "long" | "edge")) => match fuzz(k, num(2), num(3)) {
            Some((n, e)) => println!("{k} seed={} 발견 {n}번째 동작: {e}", num(2)),
            None => println!("{k} seed={} 통과 {}번", num(2), num(3)),
        },
        Some("witness") => match witness(num(2) as usize) {
            Err(e) => println!("재현 {}: 위반 {e}", num(2)),
            Ok(()) => println!("재현 {}: 위반 없음", num(2)),
        },
        Some("peek") => peek(),
        Some("timing") => timing(num(2)),
        Some("stock") => stock(a.get(2).map(String::as_str).unwrap_or("KEY")),
        Some("reuse") => reuse(),
        _ => { eprintln!("사용법: uniform|uniform32|long|edge <시드> <동작 수> | witness <1-10> | peek | timing <시드> | stock [글자] | reuse"); exit(2) }
    }
}
