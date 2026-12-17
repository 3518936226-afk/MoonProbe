///|
// Only the pending observation or the terminal JSON crosses the boundary.
// No session registry. The send closure owns a one-shot MoonBit continuation.
#external
pub type Frame

///|
extern "js" fn completed(raw : String) -> Frame =
  #| raw => ({ done: true, raw })

///|
extern "js" fn request(
  data : Bytes,
  cuts : FixedArray[Int32],
  send : (FixedArray[String]) -> Frame,
) -> Frame =
  #| (data, cuts, send) => ({
  #|   done: false, bytes: Uint8Array.from(data), cuts: Array.from(cuts), send
  #| })

///|
fn[T] advance(step : @stream.Step[T], encode : (T) -> Json) -> Frame {
  let action = step.poll() catch { e => return completed(error(e)) }
  match action {
    Done(report) => completed(encode(report).stringify())
    Observe(bytes, cuts, send) =>
      request(bytes, FixedArray::makei(cuts.length(), i => cuts[i]), fields => {
        let observation : @stream.Observation = {
          code: fields[0],
          value: fields[1],
          events: Array::makei(fields.length() - 2, i => fields[i + 2]),
        }
        let next = send(observation) catch { e => return completed(error(e)) }
        advance(next, encode)
      })
  }
}

///|
#export_name("startReplay")
pub fn start_replay(data : Bytes, cuts : FixedArray[Int32]) -> Frame {
  let step = @stream.start_replay(data, Array::from_fixed_array(cuts)) catch {
    e => return completed(error(e))
  }
  advance(step, diff => {
    match diff {
      None => { "status": "PASS" }
      Some(d) => { "status": "FAIL", "difference": d.to_json() }
    }
  })
}

///|
#export_name("startCheck")
pub fn start_check(
  data : Bytes,
  hooks : Hooks,
  seed : Int32,
  limit : Int32,
  shrink : Int32,
  edit : Bool,
  json_mode : Bool,
  pairwise : Bool,
) -> Frame {
  let domain = if edit { Some(fn(b) { accepts(hooks, b) }) } else { None }
  let step = @stream.start_check(
    data,
    seed~,
    limit~,
    shrink~,
    json_mode~,
    pairwise~,
    domain?,
  ) catch {
    e => return completed(error(e))
  }
  advance(step, report => report.to_json())
}

///|
#export_name("startPrefixes")
pub fn start_prefixes(
  data : Bytes,
  hooks : Hooks,
  seed : Int32,
  limit : Int32,
  shrink : Int32,
  edit : Bool,
  pairwise : Bool,
) -> Frame {
  let domain = if edit { Some(fn(b) { accepts(hooks, b) }) } else { None }
  let step = @stream.start_prefixes(
    data,
    seed~,
    limit~,
    shrink~,
    pairwise~,
    domain?,
  ) catch {
    e => return completed(error(e))
  }
  advance(step, report => report.to_json())
}

///|
#export_name("startVerify")
pub fn start_verify(raw : String, hooks : Hooks, edit : Bool) -> Frame {
  let domain = if edit { Some(fn(b) { accepts(hooks, b) }) } else { None }
  let step = @stream.start_verify(raw, domain?) catch {
    e => return completed(error(e))
  }
  advance(step, report => report.to_json())
}
