///|
/// A nonempty result is uniquely described by its last byte and one of:
///   (prefix, byte)  or  (nonempty prefix, cut, byte).
/// Node 0 is the empty prefix. Parents precede all their children.
priv struct PrefixNode {
  parent : Int32
  last : Byte
  separated : Bool
  width : Int32
  boundaries : Int32
}

///|
/// For a fixed payload, all subsets of the original cut list are distinct.
fn exact_cuts(p : Partition, budget : Int32) -> Iter[Partition]? {
  let m = p.cuts.length()
  if m > 12 || (1 << m) - 1 > budget {
    return None
  }
  let buckets : Array[Array[Int32]] = Array::makei(m + 1, _ => [])
  for mask = 0; mask < (1 << m) - 1; mask = mask + 1 {
    let mut count = 0
    let mut bits = mask
    while bits != 0 {
      bits = bits & (bits - 1)
      count += 1
    }
    buckets[count].push(mask)
  }
  let mut row = 0
  let mut i = 0
  Some(
    Iter(fn() {
      while row < m {
        if i >= buckets[row].length() {
          i = 0
          row += 1
          continue
        }
        let mask = buckets[row][i]
        i += 1
        let cuts = []
        for j in 0..<m {
          if (mask & (1 << j)) != 0 {
            cuts.push(p.cuts[j])
          }
        }
        return Some({ ..p, cuts, })
      }
      None
    }),
  )
}

///|
/// Count distinct results before allocating any prefix nodes. After a cut,
/// every nonempty prefix already seen may be separated from a future byte.
/// Both sets of prefix IDs are growing intervals, so a repeated byte only
/// adds extensions of the prefixes it has not already seen.
fn exact_size(p : Partition, budget : Int32) -> Int32? {
  // The empty plan and every nonempty prefix already give n+1 results.
  if p.data.length() > budget {
    return None
  }
  let plain = Array::make(256, 0)
  let split = Array::make(256, 1)
  let mut total = 1
  let mut limit = 1
  let mut next = 0
  for i in 0..<p.data.length() {
    if next < p.cuts.length() && p.cuts[next] == i {
      limit = total
      next += 1
    }
    let key = p.data[i].to_int()
    let added = total - plain[key] + (limit - split[key])
    plain[key] = total
    split[key] = limit
    total += added
    // The original is the one result we never have to propose.
    if total - 1 > budget {
      return None
    }
  }
  Some(total)
}

///|
/// Retrieve only plans the caller visits. Long repeated inputs need one node
/// per distinct prefix, not a separate copy of every prefix's byte string.
fn restore_prefix(nodes : Array[PrefixNode], id : Int32) -> Partition {
  let bytes = Array::make(nodes[id].width, b'\x00')
  let cuts = Array::make(nodes[id].boundaries, 0)
  let mut cursor = id
  while cursor > 0 {
    let step = nodes[cursor]
    bytes[step.width - 1] = step.last
    if step.separated {
      cuts[step.boundaries - 1] = step.width - 1
    }
    cursor = step.parent
  }
  { data: Bytes::from_array(bytes), cuts, }
}

///|
/// Generate all legal subsequences once, in increasing (bytes, cuts) order.
/// Ties use creation order. The original is the only plan of maximum size.
fn exact_candidates(
  p : Partition,
  allow_bytes : Bool,
  budget : Int32,
) -> Iter[Partition]? {
  if !allow_bytes {
    return exact_cuts(p, budget)
  }
  guard exact_size(p, budget) is Some(total) else { return None }
  // The n+1 uncut prefixes are all reachable. If the count attains
  // this lower bound, they exhaust the space and the original is last.
  // Deliver the others directly, with no prefix graph or sort.
  if total == p.data.length() + 1 {
    let mut width = 0
    return Some(
      Iter(fn() {
        if width >= p.data.length() {
          return None
        }
        let data = p.data[:width].to_owned()
        width += 1
        Some({ data, cuts: [], })
      }),
    )
  }
  let nodes : Array[PrefixNode] = [
    { parent: 0, last: b'\x00', separated: false, width: 0, boundaries: 0, },
  ]
  let plain = Array::make(256, 0)
  let split = Array::make(256, 1)
  let mut limit = 1
  let mut next = 0
  for i in 0..<p.data.length() {
    let stop = nodes.length()
    if next < p.cuts.length() && p.cuts[next] == i {
      limit = stop
      next += 1
    }
    let last = p.data[i]
    let key = last.to_int()
    for parent in plain[key]..<stop {
      nodes.push({
        parent,
        last,
        separated: false,
        width: nodes[parent].width + 1,
        boundaries: nodes[parent].boundaries,
      })
    }
    for parent in split[key]..<limit {
      nodes.push({
        parent,
        last,
        separated: true,
        width: nodes[parent].width + 1,
        boundaries: nodes[parent].boundaries + 1,
      })
    }
    plain[key] = stop
    split[key] = limit
  }
  let order = Array::makei(total, i => i)
  order.sort_by((i, j) => {
    let a = nodes[i]
    let b = nodes[j]
    if a.width != b.width {
      a.width.compare(b.width)
    } else if a.boundaries != b.boundaries {
      a.boundaries.compare(b.boundaries)
    } else {
      i.compare(j)
    }
  })
  let mut pos = 0
  Some(
    Iter(fn() {
      if pos + 1 >= total {
        return None
      }
      let plan = restore_prefix(nodes, order[pos])
      pos += 1
      Some(plan)
    }),
  )
}

///|
/// Number of alternative byte/cut plans required to guarantee an exact
/// comparison, before domain filtering. None means more than 4096.
/// Validates size and offsets only. Never calls the model, domain or parser.
pub fn Reference::exact_budget(
  self : Reference,
  data : Bytes,
  cuts~ : Array[Int32] = [],
) -> Int32? raise StreamError {
  validate_cuts(data.length(), cuts, max_bytes=DEEP_BYTES)
  if self.domain is None && !self.json_mode {
    let m = cuts.length()
    return if m <= 12 { Some((1 << m) - 1) } else { None }
  }
  exact_size({ data, cuts, }, 4096).map(n => n - 1)
}
