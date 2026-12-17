///|
/// Adapt byte schedules to a text feed. Empty deltas retain their physical
/// feed position. A scalar becomes visible only when its last byte arrives.
/// Reject malformed UTF-8 including a truncated tail, and keep all BOMs.
pub fn text_chunks(
  data : Bytes,
  cuts : Array[Int32],
) -> Array[String] raise StreamError {
  validate_cuts(data.length(), cuts)
  let mut start = 0
  let out = []
  for i = 0; i <= cuts.length(); i = i + 1 {
    let stop = if i < cuts.length() { cuts[i] } else { data.length() }
    let mut end = stop
    // A valid trailing partial scalar holds back at most three bytes.
    while end < data.length() && end > start && (data[end] & 0xC0) == 0x80 {
      end -= 1
      if stop - end > 3 {
        raise Invalid("malformed UTF-8")
      }
    }
    let s = @utf8.decode(data[start:end], ignore_bom=false) catch {
      _ => raise Invalid("malformed UTF-8")
    }
    out.push(s)
    start = end
  }
  out
}
