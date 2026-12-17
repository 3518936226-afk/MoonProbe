///|
pub(all) suberror StreamError {
  Invalid(String)
  Unstable
}

///|
fn validate_cuts(n : Int32, cuts : Array[Int32]) -> Unit raise StreamError {
  if n > 4096 {
    raise Invalid("payload exceeds 4096 bytes")
  }
  let mut last = 0
  for k in cuts {
    if k <= last || k >= n {
      raise Invalid("cuts must be increasing interior byte offsets")
    }
    last = k
  }
}

///|
/// Materialize a partition. An empty input still gives one (empty) feed.
pub fn chunks(
  data : Bytes,
  cuts : Array[Int32],
) -> Array[Bytes] raise StreamError {
  validate_cuts(data.length(), cuts)
  let result = []
  let mut start = 0
  for stop in cuts {
    result.push(data[start:stop].to_owned())
    start = stop
  }
  result.push(data[start:].to_owned())
  result
}
