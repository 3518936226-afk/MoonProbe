///|
/// Deliberately incorrect: decode incomplete UTF-8 separately on each feed.
fn broken(data : Bytes, cuts : Array[Int32]) -> @partition.Observation {
  let parts = @partition.chunks(data, cuts) catch {
    _ => abort("invalid schedule")
  }
  {
    code: "ok",
    value: parts.map(p => @utf8.decode_lossy(p)).join(""),
    events: [],
  }
}

///|
/// Minimal demonstration of buffering until end-of-stream.
fn buffered(data : Bytes, cuts : Array[Int32]) -> @partition.Observation {
  let parts = @partition.chunks(data, cuts) catch {
    _ => abort("invalid schedule")
  }
  let bytes : Array[Byte] = []
  for part in parts {
    for b in part {
      bytes.push(b)
    }
  }
  {
    code: "ok",
    value: @utf8.decode_lossy(Bytes::from_array(bytes)),
    events: [],
  }
}

///|
fn main {
  let report = @partition.check(b"{\"x\":\"雪\"}", broken) catch {
    _ => abort("check failed")
  }
  guard report.status == "FAIL" else { abort("expected a decoding failure") }
  let saved = report.to_json().stringify()
  let before = @partition.verify_witness(saved, broken) catch {
    _ => abort("invalid record or unstable decoder")
  }
  let fixed = @partition.verify_witness(saved, buffered) catch {
    _ => abort("invalid record or unstable replacement")
  }
  guard before.status == "FAIL" &&
    before.original is Some(_) &&
    before.reduced is Some(_) &&
    fixed.status == "PASS" else {
    abort("one of the two schedules still fails or changed")
  }
  println(saved)
}
