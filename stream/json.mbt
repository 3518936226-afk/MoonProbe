///|
/// Duplicate names and malformed UTF-8 must not become new, misleading
/// reproductions. Use the existing depth-aware decoder as the authority.
fn valid_json(data : Bytes) -> Bool {
  if data.has_prefix(b"\xef\xbb\xbf") {
    return false
  }
  try {
    ignore(@probe.parse_bounded_json(@utf8.decode(data, ignore_bom=false)))
    true
  } catch {
    _ => false
  }
}

///|
/// Enumerate the non-leaf subtrees of a balanced split on sibling indices.
/// Each drop consumes one separator per item. The last group uses its
/// preceding comma. The whole parent is never a candidate here.
fn group_spans(
  bounds : Array[Int32],
  end : Int32,
  ranges : Array[(Int32, Int32)],
  lo : Int32,
  hi : Int32,
) -> Unit {
  if hi - lo <= 1 {
    return
  }
  if hi < bounds.length() {
    ranges.push((bounds[lo] + 1, bounds[hi] + 1))
  } else if lo > 0 {
    ranges.push((bounds[lo], end))
  }
  let pivot = (lo + hi) / 2
  group_spans(bounds, end, ranges, lo, pivot)
  group_spans(bounds, end, ranges, pivot, hi)
}

///|
/// On a prevalidated document, locate complete sibling ranges by byte
/// offset. Do not stringify the tree: doing so erases escape spellings,
/// whitespace, numeric lexemes and the very boundaries being tested.
fn peers(data : Bytes) -> Array[(Int32, Int32)] {
  let stack : Array[Array[Int32]] = []
  let ranges : Array[(Int32, Int32)] = []
  let mut quoted = false
  let mut escaped = false
  for i, b in data {
    if quoted {
      if escaped {
        escaped = false
      } else if b == b'\\' {
        escaped = true
      } else if b == b'"' {
        quoted = false
      }
    } else if b == b'"' {
      quoted = true
    } else if b == b'[' || b == b'{' {
      stack.push([i])
    } else if b == b',' {
      stack[stack.length() - 1].push(i)
    } else if b == b']' || b == b'}' {
      let bounds = stack.pop().unwrap()
      // A wide container can exhaust the visit budget one sibling at a time.
      // Probe the interior too, since both edges may be required.
      // On small containers the extra probes can crowd out single drops.
      if bounds.length() >= 16 {
        ranges.push((bounds[1] + 1, bounds[bounds.length() - 1] + 1))
        group_spans(bounds, i, ranges, 0, bounds.length())
      }
      for j = 0; j < bounds.length(); j = j + 1 {
        let (lo, hi) = if j + 1 < bounds.length() {
          (bounds[j] + 1, bounds[j + 1] + 1)
        } else {
          (bounds[j] + (if j == 0 { 1 } else { 0 }), i)
        }
        if lo < hi {
          ranges.push((lo, hi))
        }
      }
    }
  }
  ranges.sort_by((a, b) => {
    let by_length = (b.1 - b.0).compare(a.1 - a.0)
    if by_length == 0 {
      a.0.compare(b.0)
    } else {
      by_length
    }
  })
  ranges
}
