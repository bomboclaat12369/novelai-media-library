"""Rebuild the embedded GLM-4.6 byte ranks from Z.ai's pinned tokenizer.json."""
import gzip
import hashlib
import json
import pathlib
import struct
import sys

source = pathlib.Path(sys.argv[1]).read_bytes()
if hashlib.sha256(source).hexdigest() != "9340665016419c825c4bdabbcc9acc43b7ca2c68ce142724afa829abb1be5efd":
    raise ValueError("Unexpected tokenizer revision")
model = json.loads(source)["model"]
vocab = model["vocab"]
# GLM's byte-level representation maps non-printing bytes to code points 256+.
direct = [*range(33, 127), *range(161, 173), *range(174, 256)]
decode = {chr(i): i for i in direct}
decode.update({chr(256+i): b for i, b in enumerate(b for b in range(256) if b not in direct)})
ranks = [vocab[a+b] for a, b in model["merges"]]
assert ranks == sorted(ranks) and len(set(ranks)) == len(vocab)-256 and model["ignore_merges"]
data = bytearray()
for i, (token, rank) in enumerate(sorted(vocab.items(), key=lambda pair: pair[1])):
    assert rank == i
    data.extend(struct.pack("<H", len(token)))
    data.extend(decode[ch] for ch in token)
pathlib.Path(__file__).with_name("glm46.gz").write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
