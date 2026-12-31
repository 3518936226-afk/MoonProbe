///|
/// This adapter belongs to the caller. The library has no moonvar dependency.
priv struct ScriptedSource {
  inner : &@slice.ByteSource
  plan : @stream.PartialRead[@slice.Refused]
}

///|
impl @slice.ByteSource for ScriptedSource with fn length(self) {
  self.inner.length()
}

///|
impl @slice.ByteSource for ScriptedSource with fn read_at(self, off, dst) {
  self.plan.read(dst.length(), n => self.inner.read_at(off, dst.sub(0, end=n)))
}

///|
test "moonvar fills a destination across short reads and reports real EOF" {
  let src : ScriptedSource = {
    inner: @slice.BytesSource::of(b"abcdef"[:]),
    plan: @stream.PartialRead::new([Limited(2), Limited(1), Unlimited]),
  }
  assert_eq(@slice.read_bytes_at(src, 1L, 5), b"bcdef")
  assert_eq(src.plan.remaining(), 0)
  try {
    ignore(@slice.read_bytes_at(src, 4L, 3))
    fail("expected a real EOF after two bytes")
  } catch {
    @slice.Truncated(offset=6L, need=3, avail=2) => ()
    e => raise e
  }
}

///|
test "mooncsv keeps row one before a scripted source error and resumes at row two" {
  let fault = @slice.Truncated(offset=2L, need=2, avail=0)
  let src : ScriptedSource = {
    inner: @slice.BytesSource::of(b"a\nb\n"[:]),
    plan: @stream.PartialRead::new([Limited(2), Err(fault)]),
  }
  let reader = @csv.SourceReader::from_source(
    src,
    dialect={ ..@csv.Dialect::csv(), has_header: false, },
    chunk_size=4,
  )
  assert_eq(reader.next_record().unwrap().fields(), ["a"][:])
  assert_eq(src.plan.remaining(), 1)
  try {
    ignore(reader.next_record())
    fail("expected a source error on read two")
  } catch {
    @csv.InvalidDialect(msg) =>
      assert_eq(msg, "byte source read failed: \{fault}")
    e => raise e
  }
  assert_eq(src.plan.remaining(), 0)
  // This retry is explicit. The script neither retries nor advances a cursor.
  assert_eq(reader.next_record().unwrap().fields(), ["b"][:])
  assert_true(reader.next_record() is None)
}

///|
/// Fix the failure at the same byte position while changing the number of
/// calls. A failure tied to "read #2" would move when a cut is deleted.
test "all eight partitions deliver both rows before the same I/O failure" {
  let prefix = b"a\nb\n"
  let source = @slice.BytesSource::of((prefix + b"c\n")[:])
  let fault = @slice.Truncated(offset=4L, need=2, avail=0)
  let error = @csv.InvalidDialect("byte source read failed: \{fault}")
  @stream.assert_chunks(
    prefix,
    parts => {
      let ops : Array[@stream.PartialOp[@slice.Refused]] = parts.map(p => {
        @stream.Limited(p.length())
      })
      ops.push(Err(fault))
      let src : ScriptedSource = {
        inner: source,
        plan: @stream.PartialRead::new(ops),
      }
      let got = read_all(
        src,
        4,
        { ..@csv.Dialect::csv(), has_header: false, },
        false,
      )
      assert_eq(src.plan.remaining(), 0)
      got
    },
    expected={
      code: Show::to_string(error),
      value: "",
      events: ["row/1/[\"YQ==\"]", "row/2/[\"Yg==\"]"],
    },
    exhaustive=true,
  )
}

///|
/// read_bytes_at is positional. Retry the whole requested range explicitly.
test "moonvar sweep interrupts every refill of an exact read" {
  let error = @slice.Overflow("injected read failure")
  let count = @stream.sweep_reads(
    error,
    (plan, fault) => {
      let src : ScriptedSource = {
        inner: @slice.BytesSource::of(b"abcdef"[:]),
        plan,
      }
      let read = fn() -> Bytes? raise @slice.Refused {
        Some(@slice.read_bytes_at(src, 1L, 5)) catch {
          e => if e == error { None } else { raise e }
        }
      }
      let first = read()
      match fault {
        None => first == Some(b"bcdef")
        Some(Once(_)) => first is None && read() == Some(b"bcdef")
        Some(Persistent(_)) => first is None && read() is None
      }
    },
    ops=[Limited(2), Limited(1)],
    limit=3,
  )
  assert_eq(count, 3)
}

///|
/// This fixture has one unquoted field per line. A failed read cannot
/// complete an unterminated row. One retry suffices to distinguish modes.
test "mooncsv sweeps every partition through the EOF probe, preserving rows across retry" {
  let data = b"a\nb\n"
  let error = @slice.Overflow("injected read failure")
  let expected = ["a", "b"]
  let schedules = [[]]
  for cuts in @stream.cut_plans(data.length(), limit=7) {
    schedules.push(cuts)
  }
  let mut positions = 0
  for cuts in schedules {
    let parts = @stream.chunks(data, cuts)
    let offsets = [0]
    for part in parts {
      offsets.push(offsets.last().unwrap() + part.length())
    }
    let count = @stream.sweep_reads(
      error,
      (plan, fault) => {
        let src : ScriptedSource = {
          inner: @slice.BytesSource::of(data[:]),
          plan,
        }
        let reader = @csv.SourceReader::from_source(
          src,
          dialect={ ..@csv.Dialect::csv(), has_header: false, },
          chunk_size=data.length(),
        )
        let rows = []
        let drain = fn() -> Bool raise @csv.Refused {
          try {
            while reader.next_record() is Some(row) {
              rows.push(row.fields()[0])
            }
            true
          } catch {
            @csv.InvalidDialect(msg) if msg ==
              "byte source read failed: \{error}" => false
            e => raise e
          }
        }
        let eof = drain()
        match fault {
          None => eof && rows == expected
          Some(point) => {
            let prefix = data[:offsets[point.at() - 1]]
            let completed = prefix.iter().filter(b => b == b'\n').count()
            let before = expected[:completed].to_owned()
            if eof || rows != before {
              return false
            }
            match point {
              Once(_) => drain() && rows == expected
              Persistent(_) => !drain() && rows == before
            }
          }
        }
      },
      ops=parts.map(p => @stream.Limited(p.length())),
      limit=data.length() + 1,
    )
    assert_eq(count, parts.length() + 1)
    positions += count
  }
  assert_eq(schedules.length(), 8)
  assert_eq(positions, 28)
}
