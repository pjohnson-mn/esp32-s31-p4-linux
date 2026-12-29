# SPDX-License-Identifier: BSD-2-Clause
"""Opt-in Waveshare N32R32 packaging. Never write to hardware."""
from hashlib import sha256
import os
from pathlib import Path
from struct import pack, unpack_from
import subprocess
from tempfile import TemporaryDirectory

PROFILE = "s31-waveshare-zero-n32r32"
FLASH = "/soc/flash@40000000"
PARTS = FLASH + "/partitions"
SLOTS = (
    ("spl",          0x002000, 0x00c000, "spl_app.bin"),
    ("u-boot-fit",   0x00e000, 0x050000, "u-boot.itb"),
    ("dtb",          0x05e000, 0x010000, "esp32s31-waveshare-zero.dtb"),
    ("radio-bundle", 0x06e000, 0x1a0000, "radio.bin"),
    ("persist",      0x20e000, 0x082000, None),
    ("linux",        0x290000, 0x6d0000, "xipImage"),
    ("rootfs",       0x960000, 0xc00000, "rootfs.squashfs"),
    ("storage",     0x1560000, 0xaa0000, None),
)
ORIGINAL = SLOTS[:6] + (
    ("rootfs",  0x960000, 0x6a0000, "rootfs.squashfs"),
    ("storage", 0x1000000, 0x1000000, None),
)


def check(ok, reason):
    if not ok:
        raise ValueError("N32R32: " + reason)


def cells(*args):
    return pack(">%dI" % len(args), *args)


def index_fdt(data):
    """Index node names and property payloads in a v17 flattened tree."""
    magic, total, pos, strings, _, version, _, _, nstrings, nstruct = unpack_from(">10I", data)
    end = pos + nstruct
    check(magic == 0xd00dfeed and version == 17 and
          40 <= pos < end <= total <= len(data) and strings + nstrings <= total,
          "invalid DTB header")
    nodes, props, stack = {}, {}, []
    while pos + 4 <= end:
        token, = unpack_from(">I", data, pos)
        pos += 4
        if token == 1:
            stop = data.index(b"\0", pos, end)
            name = data[pos:stop].decode("ascii")
            path = stack[-1].rstrip("/") + "/" + name if stack else "/"
            check(path not in nodes, "duplicate DT node " + path)
            nodes[path] = slice(pos, stop)
            stack.append(path)
            pos = (stop + 4) & ~3
        elif token == 2:
            stack.pop()
        elif token == 3:
            size, offset = unpack_from(">II", data, pos)
            pos += 8
            check(offset < nstrings and pos + size <= end, "bad property bounds")
            start = strings + offset
            name = data[start:data.index(b"\0", start, strings + nstrings)].decode("ascii")
            key = (stack[-1], name)
            check(key not in props, "duplicate DT property")
            props[key] = slice(pos, pos + size)
            pos = (pos + size + 3) & ~3
        elif token == 4:
            continue
        elif token == 9 and not stack:
            return nodes, props
        else:
            break
    raise ValueError("N32R32: malformed DTB")


def inspect(data, slots, extents):
    nodes, props = index_fdt(data)

    def expect(path, name, value):
        key = (path, name)
        check(key in props and data[props[key]] == value, "unexpected " + path + " " + name)

    expect("/", "model", b"Waveshare ESP32-S31-Zero\0")
    expect("/memory@50000000", "reg", cells(0x50000000, 0x2000000))
    expect(FLASH, "reg", cells(0x40000000, 0x1000000))
    expect(PARTS, "compatible", b"fixed-partitions\0")
    expect("/soc/radio", "espressif,cramfs-xip-extents", cells(*extents))
    paths = [PARTS + "/partition@%x" % slot[1] for slot in slots]
    check([p for p in nodes if p.startswith(PARTS + "/")] == paths,
          "partition list or order changed")
    end = 0x2000
    for path, (name, addr, length, _) in zip(paths, slots):
        check(addr == end and not (addr | length) & 4095 and length > 0, "bad slot " + name)
        end = addr + length
        expect(path, "reg", cells(addr, length))
        expect(path, "label", name.encode() + b"\0")
        if name == "rootfs":
            expect(path, "linux,rootfs", b"")
            expect(path, "read-only", b"")
    check(end == 0x2000000, "not a 32 MiB map")
    return nodes, props


def resized_dtb(blob, extents):
    # Only three fixed-size fields change. Keep phandles, order and radio extents.
    data = bytearray(blob)
    nodes, props = inspect(data, ORIGINAL, extents)
    old = PARTS + "/partition@1000000"
    check(data.count(b"partition@1000000\0") == 1, "storage has path references")
    data[props[PARTS + "/partition@960000", "reg"]] = cells(*SLOTS[6][1:3])
    data[props[old, "reg"]] = cells(*SLOTS[7][1:3])
    data[nodes[old]] = b"partition@1560000"
    check(len(data) == len(blob), "DTB resized unexpectedly")
    inspect(data, SLOTS, extents)
    return bytes(data)


def package(images, extents):
    cfg = Path(__file__).resolve().parents[1] / "genimage.cfg"
    check(sha256(cfg.read_bytes()).hexdigest() ==
          "91f1d6cdaf3f8cb3db90fa48b00693cd651312abdd2c9aaf24e3b992542ddd18",
          "base genimage.cfg changed, review boot offsets")
    payloads = {}
    for name, address, length, filename in SLOTS:
        if filename:
            blob = (images / filename).read_bytes()
            check(0 < len(blob) <= length, "%s has %d bytes, capacity %d" %
                  (name, len(blob), length))
            payloads[name] = blob
    fs = payloads["rootfs"]
    check(fs[:4] == b"hsqs" and len(fs) >= 96 and
          96 <= unpack_from("<Q", fs, 40)[0] <= len(fs), "invalid SquashFS size or magic")
    check(len(extents) == 12, "expected four radio roles")
    cursor = SLOTS[3][1]
    for role in range(4):
        number, base, span = extents[3*role:3*role+3]
        check(number == role and base == cursor and span > 0 and span % 4096 == 0,
              "radio extent mismatch")
        cursor += span
    check(cursor == SLOTS[3][1] + len(payloads["radio-bundle"]), "radio size mismatch")
    payloads["dtb"] = resized_dtb(payloads["dtb"], extents)
    print("N32R32 rootfs %d bytes, %d spare, %d beyond XIP" %
          (len(fs), SLOTS[6][2] - len(fs), max(0, len(fs) - ORIGINAL[6][2])))
    # Omit persist and all unused space at the end. Both starts are erase-aligned.
    result = [PROFILE + ".dtb"]
    with TemporaryDirectory(prefix=".n32-", dir=images) as tmp:
        tmp = Path(tmp)
        dtb = tmp / result[0]
        dtb.write_bytes(payloads["dtb"])
        host = Path(os.environ.get("HOST_DIR", images.parent / "host")) / "bin"
        if (host / "dtc").is_file():
            subprocess.run([str(host / "dtc"), "-q", "-I", "dtb", "-O", "dtb",
                            "-o", os.devnull, str(dtb)], check=True)
        for start, limit, entries in [(0x2000, 0x20e000, SLOTS[:4]),
                                      (0x290000, 0x1560000, SLOTS[5:7])]:
            buf = bytearray()
            for name, offset, _, _ in entries:
                check(offset >= start + len(buf), "segment overlap")
                buf.extend(b"\xff" * (offset - start - len(buf)))
                buf.extend(payloads[name])
            buf.extend(b"\xff" * (-len(buf) % 4096))
            check(start + len(buf) <= limit, "segment exceeds boundary")
            filename = PROFILE + "-at-0x%06x.bin" % start
            result.append(filename)
            path = tmp / filename
            path.write_bytes(buf)
            stored = path.read_bytes()
            check(stored == buf, "segment readback failed")
            for name, offset, _, _ in entries:
                check(stored.startswith(payloads[name], offset - start), "bad placement " + name)
            print("N32R32 %s [%#x, %#x)" % (filename, start, start + len(buf)))
        for filename in result:
            (tmp / filename).replace(images / filename)
    print("N32R32 split images only. Back up all flash before changing storage layout.")
    return result
