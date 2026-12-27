// 작은 격리 모형: VM이 자리(slot)에 페이지를 받고, 읽고, 쓰고, 돌려준다.
use vstd::prelude::*;
use crate::spec::*;
verus! {

pub struct Pages {
    pub words: usize,                    // 페이지 하나의 칸 수(한 칸은 u64)
    pub slots: usize,                    // VM 하나의 자리 수
    pub mem: Vec<Vec<u64>>,              // mem[페이지] = 내용
    pub owner: Vec<usize>,               // owner[페이지] = 0이면 창고, vm + 1이면 그 VM
    pub table: Vec<Vec<Option<usize>>>,  // table[vm][자리] = 페이지
}

impl Pages {
    pub open spec fn world(&self) -> World {
        Seq::new(self.table@.len(), |v: int| Seq::new(self.table@[v]@.len(), |s: int|
            match self.table@[v]@[s] { Some(p) => Some(self.mem@[p as int]@), None => None }))
    }
    pub open spec fn any_free(&self) -> bool { exists|p: int| 0 <= p < self.owner@.len() && self.owner@[p] == 0 }

    // 모든 동작의 앞뒤에서 늘 성립해야 하는 것
    pub open spec fn inv(&self) -> bool {
        &&& self.mem@.len() == self.owner@.len()
        &&& forall|p: int| 0 <= p < self.mem@.len() ==> (#[trigger] self.mem@[p])@.len() == self.words
        &&& forall|v: int| 0 <= v < self.table@.len() ==> (#[trigger] self.table@[v])@.len() == self.slots
        &&& forall|v: int, s: int| 0 <= v < self.table@.len() && 0 <= s < self.slots
                && (#[trigger] self.table@[v]@[s]) is Some ==> {
                    let p = self.table@[v]@[s]->0 as int;
                    p < self.mem@.len() && self.owner@[p] == v + 1 }
        &&& one_owner(self.table@)
        // 창고에 있는 페이지는 이미 지워져 있다
        &&& forall|p: int| 0 <= p < self.mem@.len() && self.owner@[p] == 0
                ==> (#[trigger] self.mem@[p])@ =~= zeros(self.words as nat)
    }

    pub fn new(vms: usize, slots: usize, pages: usize, words: usize) -> (r: Self)
        ensures r.inv(), r.words == words, r.world().len() == vms,
            forall|v: int, s: int| 0 <= v < vms && 0 <= s < slots ==> (#[trigger] r.world()[v][s]) is None,
    {
        let mut mem: Vec<Vec<u64>> = Vec::new();
        let mut owner: Vec<usize> = Vec::new();
        while mem.len() < pages
            invariant mem@.len() == owner@.len(), mem@.len() <= pages,
                forall|p: int| 0 <= p < mem@.len() ==> (#[trigger] mem@[p])@ =~= zeros(words as nat),
                forall|p: int| 0 <= p < owner@.len() ==> owner@[p] == 0,
            decreases pages - mem.len(),
        { mem.push(vec![0u64; words]); owner.push(0); }
        let mut table: Vec<Vec<Option<usize>>> = Vec::new();
        while table.len() < vms
            invariant table@.len() <= vms,
                forall|v: int| 0 <= v < table@.len() ==> (#[trigger] table@[v])@.len() == slots,
                forall|v: int, s: int| 0 <= v < table@.len() && 0 <= s < slots ==> (#[trigger] table@[v]@[s]) is None,
            decreases vms - table.len(),
        { table.push(vec![None; slots]); }
        Pages { words, slots, mem, owner, table }
    }

    fn lookup(&self, vm: usize, slot: usize) -> (r: Option<usize>)
        requires self.inv(),
        ensures r is Some == mapped(self.world(), vm, slot),
            r is Some ==> self.table@[vm as int]@[slot as int] == r,
    {
        if vm < self.table.len() && slot < self.slots { self.table[vm][slot] } else { None }
    }

    pub fn alloc(&mut self, vm: usize, slot: usize) -> (ok: bool)
        requires old(self).inv(),
        ensures final(self).inv(), final(self).words == old(self).words,
            alloc_ok(old(self).world(), final(self).world(), vm, slot, old(self).words as nat, old(self).any_free(), ok),
    {
        if vm >= self.table.len() || slot >= self.slots { return false; }
        if self.table[vm][slot].is_some() { return false; }
        let me = vm + 1;
        let mut p = 0;
        while p < self.owner.len()
            invariant me == vm + 1, *self == *old(self), self.inv(), p <= self.owner@.len(),
                vm < self.table@.len(), slot < self.slots, self.table@[vm as int]@[slot as int] is None,
                forall|q: int| 0 <= q < p ==> self.owner@[q] != 0,
            decreases self.owner.len() - p,
        {
            if self.owner[p] == 0 {
                self.owner[p] = me;
                self.table[vm][slot] = Some(p);
                return true;
            }
            p += 1;
        }
        false
    }

    // 페이지를 0으로 채운다
    fn scrub(&mut self, p: usize)
        requires p < old(self).mem@.len(), old(self).mem@[p as int]@.len() == old(self).words,
        ensures *final(self) == (Pages { mem: final(self).mem, ..*old(self) }),
            final(self).mem@.len() == old(self).mem@.len(),
            final(self).mem@[p as int]@ =~= zeros(old(self).words as nat),
            forall|q: int| 0 <= q < old(self).mem@.len() && q != p ==> final(self).mem@[q] == old(self).mem@[q],
    {
        let mut i = 0;
        while i < self.words
            invariant i <= self.words, p < self.mem@.len(), self.mem@[p as int]@.len() == self.words,
                *self == (Pages { mem: self.mem, ..*old(self) }), self.mem@.len() == old(self).mem@.len(),
                forall|j: int| 0 <= j < i ==> self.mem@[p as int]@[j] == 0,
                forall|q: int| 0 <= q < self.mem@.len() && q != p ==> self.mem@[q] == old(self).mem@[q],
            decreases self.words - i,
        {
            self.mem[p][i] = 0;
            i += 1;
        }
    }

    pub fn release(&mut self, vm: usize, slot: usize) -> (ok: bool)
        requires old(self).inv(),
        ensures final(self).inv(), final(self).words == old(self).words, final(self).slots == old(self).slots,
            release_ok(old(self).world(), final(self).world(), vm, slot, ok),
    {
        match self.lookup(vm, slot) {
            None => false,
            Some(p) => {
                self.scrub(p);
                self.table[vm][slot] = None;
                self.owner[p] = 0;
                true
            }
        }
    }

    // VM을 없앤다: 가진 페이지를 모두 돌려준다
    pub fn destroy(&mut self, vm: usize)
        requires old(self).inv(),
        ensures final(self).inv(), final(self).words == old(self).words,
            destroy_ok(old(self).world(), final(self).world(), vm),
    {
        if vm >= self.table.len() { return; }
        let mut s = 0;
        while s < self.slots
            invariant self.inv(), s <= self.slots, vm < self.table@.len(),
                self.words == old(self).words, self.slots == old(self).slots,
                self.world().len() == old(self).world().len(),
                forall|v: int| 0 <= v < self.table@.len() && v != vm ==> (#[trigger] self.world()[v]) == old(self).world()[v],
                forall|t: int| 0 <= t < s ==> (#[trigger] self.world()[vm as int][t]) is None,
            decreases self.slots - s,
        {
            self.release(vm, s);
            s += 1;
        }
    }

    pub fn write(&mut self, vm: usize, slot: usize, off: usize, x: u64) -> (ok: bool)
        requires old(self).inv(),
        ensures final(self).inv(), final(self).words == old(self).words,
            write_ok(old(self).world(), final(self).world(), vm, slot, off, x, ok),
    {
        match self.lookup(vm, slot) {
            Some(p) if off < self.words => { self.mem[p][off] = x; true }
            _ => false,
        }
    }

    pub fn read(&self, vm: usize, slot: usize, off: usize) -> (r: Option<u64>)
        requires self.inv(),
        ensures read_ok(self.world(), vm, slot, off, r),
    {
        match self.lookup(vm, slot) {
            Some(p) if off < self.words => Some(self.mem[p][off]),
            _ => None,
        }
    }
}

} // verus!
