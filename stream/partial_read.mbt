// SPDX-License-Identifier: MIT
// MoonBit port of partial-io 0.5.4, src/lib.rs and src/read.rs.
// https://github.com/sunshowers-code/partial-io/tree/d082d7d7859506d81752e688b3ac9f322af2c64c
// MIT License
//
// Copyright (c) The partial-io Contributors.
// Originally copyright (c) Facebook, Inc. and its affiliates.
//
// Permission is hereby granted, free of charge, to any person obtaining a copy
// of this software and associated documentation files (the "Software"), to deal
// in the Software without restriction, including without limitation the rights
// to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
// copies of the Software, and to permit persons to whom the Software is
// furnished to do so, subject to the following conditions:
//
// The above copyright notice and this permission notice shall be included in all
// copies or substantial portions of the Software.
//
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
// IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
// FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
// AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
// LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
// OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
// SOFTWARE.

///|
/// One operation per read call. Limited caps the request, not the result.
/// Err raises the caller's own error without calling the source.
pub(all) enum PartialOp[E] {
  Limited(Int32)
  Unlimited
  Err(E)
}

///|
/// A script for one run. Create a fresh instance for each replay.
pub struct PartialRead[E] {
  priv ops : Array[PartialOp[E]]
  priv mut index : Int32
  priv mut calls : Int32
  priv fault : (ReadFault, E)?
}

///|
/// Snapshot the operations. An explicit Limited(0) delegates a zero-byte
/// request, which some readers interpret as EOF. To replay a sweep point
/// set fault=(Once(n), error) or fault=(Persistent(n), error).
pub fn[E] PartialRead::new(
  ops : Array[PartialOp[E]],
  fault? : (ReadFault, E),
) -> PartialRead[E] raise StreamError {
  for op in ops {
    if op is Limited(n) && n < 0 {
      raise Invalid("negative read limit")
    }
  }
  if fault is Some((point, _)) && point.at() < 1 {
    raise Invalid("read fault positions start at 1")
  }
  { ops: ops.copy(), index: 0, calls: 0, fault, }
}

///|
/// Unused script operations. An interrupt from a sweep leaves these intact.
pub fn[E] PartialRead::remaining(self : PartialRead[E]) -> Int32 {
  self.ops.length() - self.index
}

///|
/// Pass the destination length and a reader that honors the supplied size.
/// Consume a step even when the underlying read raises. After the last
/// scripted step reads pass through. A sweep fault interrupts before any
/// script step or source call. The caller owns retries and offsets.
pub fn[E : Error, T] PartialRead::read(
  self : PartialRead[E],
  capacity : Int32,
  inner : (Int32) -> T raise E,
) -> T raise E {
  self.calls += 1
  if self.fault is Some((point, error)) {
    let hit = match point {
      Once(n) => self.calls == n
      Persistent(n) => self.calls >= n
    }
    if hit {
      raise error
    }
  }
  guard self.ops.get(self.index) is Some(op) else { return inner(capacity) }
  self.index += 1
  match op {
    Limited(n) => inner(capacity.min(n))
    Unlimited => inner(capacity)
    Err(error) => raise error
  }
}

///|
/// Interrupt a one-based read call once, or that call and every subsequent one.
/// The position is a call ordinal, including any attempt to read at EOF.
#derive(Eq)
pub(all) enum ReadFault {
  Once(Int32)
  Persistent(Int32)
}

///|
/// One-based position in the control run.
pub fn ReadFault::at(self : ReadFault) -> Int32 {
  match self {
    Once(n) | Persistent(n) => n
  }
}

///|
/// Sweep the actual read calls of a deterministic consumer. The control
/// (None) checks its normal result, then both modes run at each position.
/// Recreate the reader inside check and bound its retries. Handle the
/// expected error there and return false for a contract mismatch. Unexpected
/// exceptions propagate. limit bounds control positions, not caller runtime.
/// Returns N for 1 + 2*N runs. Reject empty or partial coverage.
///
/// Read-side adaptation of https://www.sqlite.org/testing.html#i_o_error_testing
pub fn[E] sweep_reads(
  error : E,
  check : (PartialRead[E], ReadFault?) -> Bool raise?,
  ops~ : Array[PartialOp[E]] = [],
  limit~ : Int32,
) -> Int32 raise {
  if limit < 1 {
    raise Invalid("read limit must be positive")
  }
  let control = PartialRead::new(ops)
  if !check(control, None) {
    fail("MoonProbe read control failed")
  }
  let count = control.calls
  if count == 0 || count > limit {
    raise Invalid("control made \{count} reads, expected 1..\{limit}")
  }
  for at in 1..<=count {
    for point in [Once(at), Persistent(at)] {
      let run = { ..control, index: 0, calls: 0, fault: Some((point, error)), }
      let passed = check(run, Some(point))
      if run.calls < at {
        raise Unstable
      }
      if !passed {
        let mode = if point is Once(_) { "once" } else { "persistent" }
        fail("MoonProbe read=\{at} mode=\{mode} contract failed")
      }
    }
  }
  count
}
