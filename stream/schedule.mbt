///|
/// Minimum width for our constant-weight construction, with its population.
/// C(18,9) covers every allowed input. All intermediate products fit Int32.
fn layer(m : Int32) -> (Int32, Int32) {
  let mut width = 1
  let mut size = 1
  while size < m {
    width += 1
    size = size * width / (width - width / 2)
  }
  (width, size)
}

///|
/// Number of nonempty plans sufficient for all two-position assignments in
/// pairwise mode. Does not include control runs, stability repeats or shrink.
pub fn pairwise_limit(byte_count : Int32) -> Int32 raise StreamError {
  if byte_count < 2 || byte_count > SEARCH_BYTES {
    raise Invalid("pairwise_limit requires 2..\{SEARCH_BYTES} bytes")
  }
  pairwise_limit_for_cuts(byte_count - 1)
}

///|
fn pairwise_limit_for_cuts(m : Int32) -> Int32 {
  if m == 1 {
    1
  } else if m <= 4 {
    m + 1
  } else {
    layer(m).0 + 1
  }
}

///|
/// Assign each byte position a distinct fixed-weight binary word. For any
/// two columns A and B, neither can contain the other, giving both 01 and
/// 10. The dense first plan supplies 11 and the unsplit control supplies 00.
/// Sample the layer evenly instead of biasing the low bits of a short prefix.
fn pairwise_words(
  order : Array[Int32],
  width : Int32,
  population : Int32,
) -> Array[Int32] {
  let m = order.length()
  let words = Array::make(m, 0)
  let mut index = 0
  let mut selected = 0
  for code = 1; selected < m; code = code + 1 {
    if code.popcnt() == width / 2 {
      if index == selected * population / m {
        words[order[selected] - 1] = code
        selected += 1
      }
      index += 1
    }
  }
  words
}

///|
/// A sorted, distinct candidate equals a covering row iff it has the same
/// length and all its columns carry that bit. Never retain a caller's row.
fn in_prefix(
  cuts : Array[Int32],
  words : Array[Int32],
  sizes : Array[Int32],
) -> Bool {
  for bit, n in sizes {
    if n == cuts.length() {
      let mask = 1 << bit
      if cuts.all(k => (words[k - 1] & mask) != 0) {
        return true
      }
    }
  }
  false
}

///|
/// Advance a single lexicographic cursor through arities 3..m-1.
fn advance_positions(pos : Array[Int32], m : Int32) -> Bool {
  let k = pos.length()
  let mut i = k - 1
  while i >= 0 && pos[i] == m - k + i {
    i -= 1
  }
  if i < 0 {
    let next = (k + 1).max(3)
    if next >= m {
      return false
    }
    pos.clear()
    for j in 0..<next {
      pos.push(j)
    }
  } else {
    pos[i] += 1
    for j = i + 1; j < k; j = j + 1 {
      pos[j] = pos[j - 1] + 1
    }
  }
  true
}

///|
/// Yield the dense schedule first. Defer shuffling and any covering words
/// until a second pull. Each pull owns its result, including covering rows.
fn plans(
  m : Int32,
  seed : Int32,
  limit : Int32,
  pairwise : Bool,
) -> Iter[Array[Int32]] {
  let mut left = limit
  let mut order : Array[Int32] = []
  let mut words : Array[Int32] = []
  let mut width = 0
  let sizes = []
  let mut single = 0
  let mut d = 1
  let mut start = 0
  let pos = []
  Iter(fn() {
    guard left > 0 else { None }
    left -= 1
    if left == limit - 1 {
      if m == 1 {
        left = 0
      }
      return Some(Array::makei(m, i => i + 1))
    }
    if order.is_empty() {
      order = Array::makei(m, i => i + 1)
      let mut state = seed
      for i = m - 1; i > 0; i = i - 1 {
        state = state * 1664525 + 1013904223
        order.swap(i, ((state >> 8) & 0xFFFFFF) % (i + 1))
      }
      if pairwise && m > 4 {
        let (bits, population) = layer(m)
        width = bits
        words = pairwise_words(order, bits, population)
      }
    }
    if sizes.length() < width {
      let mask = 1 << sizes.length()
      let row = []
      for i, word in words {
        if (word & mask) != 0 {
          row.push(i + 1)
        }
      }
      sizes.push(row.length())
      return Some(row)
    }
    // Skipping covering rows never consumes additional budget.
    while single < m {
      let cuts = [order[single]]
      single += 1
      if !in_prefix(cuts, words, sizes) {
        return Some(cuts)
      }
    }
    while m > 2 && d <= m / 2 {
      let a = order[start]
      let b = order[(start + d) % m]
      start += 1
      if start == (if d * 2 == m { d } else { m }) {
        d += 1
        start = 0
      }
      let cuts = [a.min(b), a.max(b)]
      if !in_prefix(cuts, words, sizes) {
        return Some(cuts)
      }
    }
    while advance_positions(pos, m) {
      let cuts = pos.map(i => order[i])
      cuts.sort()
      if !in_prefix(cuts, words, sizes) {
        return Some(cuts)
      }
    }
    left = 0
    None
  })
}

///|
/// Iterate the same nonempty cut sets as check, independently of reader output.
/// Use this to run different readers against an identical budget, even when
/// the first comparison fails. Read the unsplit control separately. Each
/// array belongs to the caller. The iterator stops if all cuts are exhausted.
pub fn cut_plans(
  byte_count : Int32,
  seed~ : Int32 = 20261213,
  limit~ : Int32 = 256,
  pairwise~ : Bool = false,
) -> Iter[Array[Int32]] raise StreamError {
  validate_search(byte_count, limit, 0, SEARCH_BYTES)
  plans(byte_count - 1, seed, limit, pairwise)
}
