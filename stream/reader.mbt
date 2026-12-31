// SPDX-License-Identifier: BSD-3-Clause
// MoonBit adaptation of Go 1.24.0 testing/iotest.TestReader and smallByteReader.
// https://github.com/golang/go/blob/go1.24.0/src/testing/iotest/reader.go#L101-L249
// Copyright 2009 The Go Authors. All rights reserved.
//
// Copyright 2009 The Go Authors.
//
// Redistribution and use in source and binary forms, with or without
// modification, are permitted provided that the following conditions are
// met:
//
//    * Redistributions of source code must retain the above copyright
// notice, this list of conditions and the following disclaimer.
//    * Redistributions in binary form must reproduce the above
// copyright notice, this list of conditions and the following disclaimer
// in the documentation and/or other materials provided with the
// distribution.
//    * Neither the name of Google LLC nor the names of its
// contributors may be used to endorse or promote products derived from
// this software without specific prior written permission.
//
// THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
// "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
// LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
// A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
// OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
// SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
// LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
// DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
// THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
// (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
// OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

///|
/// Check a positional byte source against an independent, small fixture.
/// Positive short reads are legal. Zero indicates EOF or a zero-sized buffer.
/// The callback fills the start of dst and returns the number of bytes written.
pub fn test_reader(
  read_at : (Int32, FixedArray[Byte]) -> Int32 raise?,
  expected~ : Bytes,
) -> Unit raise {
  let size = expected.length()
  if size > SEARCH_BYTES {
    raise Invalid("reader fixture exceeds \{SEARCH_BYTES} bytes")
  }
  let probe = fn(off : Int32, capacity : Int32) -> Int32 raise {
    let available = capacity.min(size - off)
    let dst = FixedArray::make(capacity, b'\x00')
    // A reported but unwritten byte must differ even for all-zero input.
    for i in 0..<available {
      dst[i] = expected[off + i].lnot()
    }
    let n = read_at(off, dst)
    if n < 0 || n > available || (n == 0 && available > 0) {
      fail(
        "MoonProbe read_at offset=\{off} capacity=\{capacity} returned=\{n} available=\{available}",
      )
    }
    for i in 0..<n {
      if dst[i] != expected[off + i] {
        fail(
          "MoonProbe read_at offset=\{off} capacity=\{capacity} byte=\{off + i} expected=\{expected[off + i].to_int()} actual=\{dst[i].to_int()}",
        )
      }
    }
    n
  }
  ignore(probe(0, 0))
  let mut offset = 0
  let mut request = 1
  while offset < size {
    offset += probe(offset, request)
    request = request % 3 + 1
  }
  ignore(probe(size, 1))
  if size > 0 {
    ignore(probe(0, size))
  }
  ignore(probe(0, size + 1))
  // Walk backwards so a sequential cursor cannot masquerade as read_at.
  for i in 0..<size {
    ignore(probe(size - 1 - i, 1))
  }
}
