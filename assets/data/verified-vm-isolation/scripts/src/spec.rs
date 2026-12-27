// 약속. 결함 패치는 이 파일을 건드리지 않습니다.
use vstd::prelude::*;
verus! {

// 밖에서 보이는 세상: world[vm][slot]은 그 VM이 그 자리에서 보는 내용. 빈 자리는 None
pub type Slot = Option<Seq<u64>>;
pub type World = Seq<Seq<Slot>>;

pub open spec fn zeros(words: nat) -> Seq<u64> { Seq::new(words, |i: int| 0u64) }

pub open spec fn valid(w: World, vm: usize, slot: usize) -> bool { vm < w.len() && slot < w[vm as int].len() }
pub open spec fn mapped(w: World, vm: usize, slot: usize) -> bool { valid(w, vm, slot) && w[vm as int][slot as int] is Some }
pub open spec fn put(w: World, vm: usize, slot: usize, x: Slot) -> World {
    w.update(vm as int, w[vm as int].update(slot as int, x))
}

// 약속 1. 한 페이지의 주인은 언제나 하나: 서로 다른 두 자리가 같은 페이지를 가리키지 않는다
pub open spec fn one_owner(table: Seq<Vec<Option<usize>>>) -> bool {
    forall|v1: int, s1: int, v2: int, s2: int|
        0 <= v1 < table.len() && 0 <= v2 < table.len()
        && 0 <= s1 < table[v1]@.len() && 0 <= s2 < table[v2]@.len()
        && #[trigger] table[v1]@[s1] is Some && #[trigger] table[v2]@[s2] == table[v1]@[s1]
        ==> v1 == v2 && s1 == s2
}

// 약속 2. 새로 받은 페이지는 모두 0이다. 다른 자리는 그대로다
pub open spec fn alloc_ok(w: World, w2: World, vm: usize, slot: usize, words: nat, any_free: bool, ok: bool) -> bool {
    if ok {
        &&& valid(w, vm, slot)
        &&& !mapped(w, vm, slot)
        &&& w2 =~~= put(w, vm, slot, Some(zeros(words)))
    } else {
        &&& w2 =~~= w
        &&& !valid(w, vm, slot) || mapped(w, vm, slot) || !any_free
    }
}

// 나머지 동작: 부른 VM의 자리만 바뀌고, 다른 VM이 보는 내용은 그대로다
pub open spec fn release_ok(w: World, w2: World, vm: usize, slot: usize, ok: bool) -> bool {
    ok == mapped(w, vm, slot) && w2 =~~= if ok { put(w, vm, slot, None) } else { w }
}
pub open spec fn destroy_ok(w: World, w2: World, vm: usize) -> bool {
    w2 =~~= if vm < w.len() { w.update(vm as int, Seq::new(w[vm as int].len(), |s: int| None::<Seq<u64>>)) } else { w }
}
pub open spec fn write_ok(w: World, w2: World, vm: usize, slot: usize, off: usize, x: u64, ok: bool) -> bool {
    &&& ok == (mapped(w, vm, slot) && off < w[vm as int][slot as int]->0.len())
    &&& w2 =~~= if ok { put(w, vm, slot, Some(w[vm as int][slot as int]->0.update(off as int, x))) } else { w }
}
pub open spec fn read_ok(w: World, vm: usize, slot: usize, off: usize, r: Option<u64>) -> bool {
    if mapped(w, vm, slot) && off < w[vm as int][slot as int]->0.len() {
        r == Some(w[vm as int][slot as int]->0[off as int])
    } else { r is None }
}

} // verus!
