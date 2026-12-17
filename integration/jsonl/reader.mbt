///|
/// Count completed yields separately from calls that return bytes, EOF or an error.
priv struct Activity {
  mut observations : Int32
  mut pauses : Int32
  mut capacity_splits : Int32
  mut boundaries : Int32
  mut positive : Int32
  mut eof : Int32
  mut errors : Int32
}

///|
fn Activity::new() -> Activity {
  {
    observations: 0,
    pauses: 0,
    capacity_splits: 0,
    boundaries: 0,
    positive: 0,
    eof: 0,
    errors: 0,
  }
}

///|
/// Each positive read ends at the next delivery boundary, reader capacity
/// or injected failure position, whichever comes first.
priv struct ScheduledReader {
  data : Bytes
  cuts : Array[Int32]
  buf : @io.ReaderBuffer
  reads : Array[Int32]
  activity : Activity
  fail_at : Int32?
  mut at : Int32
  mut next : Int32
}

///|
impl @io.Reader for ScheduledReader with fn _get_internal_buffer(self) {
  self.buf
}

///|
impl @io.Reader for ScheduledReader with fn _direct_read(
  self,
  dst,
  offset~,
  max_len~,
) {
  @async.pause()
  self.activity.pauses += 1
  if self.fail_at == Some(self.at) {
    self.activity.errors += 1
    self.reads.push(-1)
    raise @io.ReaderClosed
  }
  if self.at == self.data.length() {
    self.activity.eof += 1
    self.reads.push(0)
    return 0
  }
  let boundary = self.cuts.get(self.next).unwrap_or(self.data.length())
  let stop = boundary.min(self.fail_at.unwrap_or(self.data.length()))
  let size = (stop - self.at).min(max_len)
  guard size > 0 else { abort("invalid reader request") }
  dst.blit_from_bytes(offset, self.data, self.at, size)
  self.at += size
  self.activity.positive += 1
  if self.at < stop {
    self.activity.capacity_splits += 1
  }
  if self.at == boundary && self.next < self.cuts.length() {
    self.next += 1
  }
  self.reads.push(size)
  size
}

///|
async fn exercise(
  data : Bytes,
  cuts : Array[Int32],
  reads~ : Array[Int32],
  activity~ : Activity = Activity::new(),
  fail_at? : Int32,
) -> @stream.Observation {
  activity.observations += 1
  let before = activity.pauses
  if fail_at is Some(n) && (n < 0 || n > data.length()) {
    abort("invalid failure offset")
  }
  let reader : ScheduledReader = {
    data,
    cuts,
    activity,
    buf: @io.ReaderBuffer::new(),
    reads,
    fail_at,
    at: 0,
    next: 0,
  }
  let events = []
  let observed : @stream.Observation = try
    @jsonl.each(reader, item => events.push(item.stringify()))
  catch {
    @io.ReaderClosed => { code: "READ", value: "ReaderClosed", events, }
    @utf8.Malformed(_) => { code: "UTF8", value: "Malformed", events, }
    @json.InvalidChar(_, _)
    | @json.InvalidEof
    | @json.InvalidNumber(_, _)
    | @json.InvalidIdentEscape(_)
    | @json.DuplicateKey(_, _)
    | @json.DepthLimitExceeded as error =>
      { code: "JSON", value: error.to_string(), events, }
    other => raise other
  } noraise {
    _ => { code: "OK", value: "", events, }
  }
  assert_true(activity.pauses - before == reads.length())
  observed
}

///|
async fn observe(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  exercise(data, cuts, reads=[])
}
