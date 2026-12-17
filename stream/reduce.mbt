///|
priv struct Partition {
  data : Bytes
  cuts : Array[Int32]
}

///|
/// Deleting [lo,hi) collapses every cut inside the deleted span onto
/// its left edge. Remove merged and exterior boundaries in the same pass.
fn erase(p : Partition, lo : Int32, hi : Int32, bytes : Bool) -> Partition {
  let n = p.cuts.length()
  if !bytes {
    let cuts = Array::makei(n - (hi - lo), i => {
      if i < lo {
        p.cuts[i]
      } else {
        p.cuts[i + hi - lo]
      }
    })
    return { ..p, cuts, }
  }
  let data = p.data[:lo].to_owned() + p.data[hi:].to_owned()
  let cuts = []
  let mut prev = 0
  for k in p.cuts {
    let rebased = if k <= lo { k } else { (k - (hi - lo)).max(lo) }
    if rebased > prev && rebased < data.length() {
      cuts.push(rebased)
      prev = rebased
    }
  }
  { data, cuts, }
}

///|
priv enum Axis {
  Cuts
  Members
  BytesOnly
}

///|
/// One greedy pass over a single best partition. Never materialize all the
/// byte edits up front. An unsuccessful edit just advances the cursor.
priv struct Reduction {
  budget : Int32
  allow_bytes : Bool
  allow_empty : Bool
  ordered : Iter[Partition]?
  mut solved : Bool
  mut try_uncut : Bool
  mut try_empty : Bool
  json_mode : Bool
  mut best : Partition
  mut visits : Int32
  mut hit : Bool
  mut axis : Axis
  mut groups : Int32
  mut offset : Int32
  mut spans : Iter[(Int32, Int32)]?
  mut before : Int32
}

///|
fn Reduction::new(
  original : Partition,
  budget : Int32,
  allow_bytes : Bool,
  json_mode : Bool,
  allow_empty~ : Bool = false,
  ordered? : Iter[Partition],
) -> Reduction {
  {
    budget,
    allow_bytes,
    allow_empty,
    ordered,
    solved: false,
    try_uncut: allow_empty,
    try_empty: allow_empty && allow_bytes && !json_mode,
    json_mode,
    best: original,
    visits: 0,
    hit: false,
    axis: Cuts,
    groups: 2,
    offset: 0,
    spans: None,
    before: original.data.length(),
  }
}

///|
fn Reduction::accept(self : Reduction, next : Partition) -> Unit {
  self.best = next
  if self.ordered is Some(_) {
    self.solved = true
    return
  }
  self.offset = 0
  self.spans = None
  self.groups = (self.groups - 1).max(2)
}

///|
/// Return the next deletion range without consuming a visit. Budget exhaustion
/// is reported only if there really is another candidate to test.
fn Reduction::range(self : Reduction) -> (Int32, Int32, Bool)? {
  while true {
    if self.axis is Members {
      let spans = match self.spans {
        Some(spans) => spans
        None => {
          let spans = peers(self.best.data).iter()
          self.spans = Some(spans)
          spans
        }
      }
      if spans.next() is Some((lo, hi)) {
        return Some((lo, hi, true))
      }
      self.spans = None
      self.axis = BytesOnly
    }
    let bytes = self.axis is BytesOnly
    let n = if bytes {
      self.best.data.length()
    } else {
      self.best.cuts.length()
    }
    // A pair can be removable even when neither singleton may be
    // deleted. A whole UTF-8 string may be valid where byte fragments
    // are not. Only the differential protocol permits zero cuts.
    if bytes && self.try_empty {
      self.try_empty = false
      if n > 1 {
        return Some((0, n, true))
      }
    }
    if !bytes && self.try_uncut {
      self.try_uncut = false
      if n > 1 {
        return Some((0, n, false))
      }
    }
    if n > 1 || (self.allow_empty && n == 1) {
      let width = (n + self.groups - 1) / self.groups
      if self.offset < n {
        let lo = self.offset
        self.offset += width
        return Some((lo, self.offset.min(n), bytes))
      }
      if width > 1 {
        self.groups = (self.groups * 2).min(n)
        self.offset = 0
        continue
      }
    }
    self.groups = 2
    self.offset = 0
    if bytes {
      // A shorter payload may have made further cuts redundant.
      if self.before == self.best.data.length() {
        return None
      }
      self.before = self.best.data.length()
      self.try_uncut = self.allow_empty
      self.axis = Cuts
    } else {
      if !self.allow_bytes {
        return None
      }
      self.axis = if self.json_mode { Members } else { BytesOnly }
    }
  } nobreak {
    None
  }
}

///|
fn Reduction::propose(self : Reduction) -> Partition? {
  if self.ordered is Some(plans) {
    if self.solved {
      return None
    }
    guard plans.next() is Some(candidate) else { return None }
    self.visits += 1
    return Some(candidate)
  }
  guard self.range() is Some((lo, hi, bytes)) else { return None }
  if self.visits == self.budget {
    self.hit = true
    return None
  }
  self.visits += 1
  Some(erase(self.best, lo, hi, bytes))
}
