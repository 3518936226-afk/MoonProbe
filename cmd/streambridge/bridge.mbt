///|
/// The JS wrapper validates each observation. Copy the source bytes at the JS
/// boundary so a host callback cannot mutate a control or subsequent trial.
#external
pub type Hooks

///|
extern "js" fn invoke(
  hooks : Hooks,
  bytes : Bytes,
  cuts : FixedArray[Int32],
) -> FixedArray[String] =
  #| (hooks, bytes, cuts) => hooks.observe(Uint8Array.from(bytes), Array.from(cuts))

///|
extern "js" fn accepts(hooks : Hooks, bytes : Bytes) -> Bool =
  #| (hooks, bytes) => hooks.domain(Uint8Array.from(bytes))

///|
fn observer(
  hooks : Hooks,
  bytes : Bytes,
  cuts : Array[Int32],
) -> @stream.Observation {
  let fields = invoke(
    hooks,
    bytes,
    FixedArray::makei(cuts.length(), i => cuts[i]),
  )
  {
    code: fields[0],
    value: fields[1],
    events: Array::makei(fields.length() - 2, i => fields[i + 2]),
  }
}

///|
fn error(e : @stream.StreamError) -> String {
  let obj : Json = match e {
    @stream.Unstable => { "status": "UNSTABLE" }
    @stream.Invalid(msg) => { "status": "ERROR", "message": msg }
  }
  obj.stringify()
}

///|
#export_name("check")
pub fn run(
  data : Bytes,
  hooks : Hooks,
  seed : Int32,
  limit : Int32,
  shrink : Int32,
  edit : Bool,
  json_mode : Bool,
  pairwise : Bool,
) -> String {
  let observe = fn(b, c) { observer(hooks, b, c) }
  let domain = if edit { Some(fn(b) { accepts(hooks, b) }) } else { None }
  let report = @stream.check(
    data,
    observe,
    seed~,
    limit~,
    shrink~,
    json_mode~,
    pairwise~,
    domain?,
  ) catch {
    e => return error(e)
  }
  report.to_json().stringify()
}

///|
#export_name("verifyWitness")
pub fn verify(raw : String, hooks : Hooks, edit : Bool) -> String {
  let domain = if edit { Some(fn(b) { accepts(hooks, b) }) } else { None }
  let verified = @stream.verify_witness(
    raw,
    (b, c) => observer(hooks, b, c),
    domain?,
  ) catch {
    e => return error(e)
  }
  verified.to_json().stringify()
}

///|
#export_name("textChunks")
pub fn text_parts(data : Bytes, cuts : FixedArray[Int32]) -> String {
  let parts = @stream.text_chunks(data, Array::from_fixed_array(cuts)) catch {
    e => return error(e)
  }
  let result : Json = { "status": "PASS", "parts": parts }
  result.stringify()
}

///|
#export_name("checkPrefixes")
pub fn endpoints(
  data : Bytes,
  hooks : Hooks,
  seed : Int32,
  limit : Int32,
  shrink : Int32,
  edit : Bool,
  pairwise : Bool,
) -> String {
  let domain = if edit { Some(fn(b) { accepts(hooks, b) }) } else { None }
  let report = @stream.check_prefixes(
    data,
    (b, c) => observer(hooks, b, c),
    seed~,
    limit~,
    shrink~,
    pairwise~,
    domain?,
  ) catch {
    e => return error(e)
  }
  report.to_json().stringify()
}
