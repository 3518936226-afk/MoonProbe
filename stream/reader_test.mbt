///|
fn copy_sample(data : Bytes, off : Int32, dst : FixedArray[Byte]) -> Int32 {
  let n = dst.length().min(data.length() - off)
  for i in 0..<n {
    dst[i] = data[off + i]
  }
  n
}

///|
test "reader checks small requests even when a whole read works" {
  let data = b"abcdef"
  @stream.test_reader(
    (off, dst) => {
      let n = copy_sample(data, off, dst)
      if dst.length() == 2 && n == 2 {
        dst[1] = b'!'
      }
      n
    },
    expected=data,
  ) catch {
    Failure(msg) if msg.contains("byte=2 expected=99 actual=33") => return
    e => raise e
  }
  fail("accepted corrupt two-byte read")
}

///|
test "reader probes every offset individually and detects unwritten zero bytes" {
  let data = b"\x00\x00\x00"
  @stream.test_reader(
    (off, dst) => {
      if off == 2 && dst.length() == 1 {
        return 1
      }
      copy_sample(data, off, dst)
    },
    expected=data,
  ) catch {
    Failure(msg) if msg.contains("byte=2 expected=0 actual=255") => return
    e => raise e
  }
  fail("accepted a claimed but unwritten byte")
}

///|
test "reader checks empty, EOF, full and oversized requests" {
  let data = b"abcd"
  for (pos, width) in [(0, 0), (4, 1), (0, 4), (0, 5)] {
    @stream.test_reader(
      (off, dst) => {
        if off == pos && dst.length() == width {
          return width + 1
        }
        copy_sample(data, off, dst)
      },
      expected=data,
    ) catch {
      Failure(msg) if msg.contains(
          "offset=\{pos} capacity=\{width} returned=\{width + 1}",
        ) => continue
      e => raise e
    }
    fail("missed invalid count at offset=\{pos} capacity=\{width}")
  }
}

///|
test "reader accepts short reads but rejects early EOF and invalid counts" {
  let data = b"abcdefgh"
  @stream.test_reader(
    (off, dst) => {
      if off == data.length() || dst.length() == 0 {
        return 0
      }
      dst[0] = data[off]
      1
    },
    expected=data,
  )
  @stream.test_reader((_, _) => 0, expected=b"")
  for count in [-1, 0] {
    @stream.test_reader(
      (_, dst) => if dst.length() == 0 { 0 } else { count },
      expected=data,
    ) catch {
      Failure(msg) if msg.contains("offset=0 capacity=1 returned=\{count}") =>
        continue
      e => raise e
    }
    fail("accepted invalid progress")
  }
}

///|
test "reader propagates source errors and bounds per-byte work" {
  try {
    @stream.test_reader((_, _) => raise @stream.Unstable, expected=b"x")
    fail("source error disappeared")
  } catch {
    @stream.Unstable => ()
    e => raise e
  }
  try {
    @stream.test_reader(
      (_, _) => fail("called source"),
      expected=Bytes::make(32769, b'x'),
    )
    fail("accepted oversized fixture")
  } catch {
    @stream.Invalid(_) => ()
    e => raise e
  }
}
