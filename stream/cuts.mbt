///|
pub(all) suberror StreamError {
  Invalid(String)
  Unstable
}

///|
/// At 32767 cut positions the pairwise rank product still fits Int32.
const SEARCH_BYTES : Int32 = 32768

///|
/// Prefix enumeration and reference deletion search can visit every subinput.
const DEEP_BYTES : Int32 = 4096

///|
fn validate_cuts(
  n : Int32,
  cuts : Array[Int32],
  max_bytes~ : Int32 = SEARCH_BYTES,
) -> Unit raise StreamError {
  if n > max_bytes {
    raise Invalid("payload exceeds \{max_bytes} bytes")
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
