"""The design build upload's unpacking (``server.design.unpack``): no database needed.

Each guard has its test: only files and folders (a symbolic or hard link, a device,
a pipe is refused by name), only clean relative names (absolute, ``../``, an escape
through a folder), nothing written outside the build's folder, an entry named twice,
the file and unpacked-size caps naming the size and the cap, the manifest and its
mark, and which recordings make a build private.
"""

from __future__ import annotations

import errno
import gzip
import io
import json
import os
import tarfile
import time
import tracemalloc

import pytest

from server.design import pages, settings
from server.design import unpack as unpack_module
from server.design.manifest import read, refusal
from server.design.unpack import BuildRefused, facts, unpack

MANIFEST = {
    "$design": "sikstack-design-build",
    "source": {"repo": "platform", "commit": "abc123", "branch": "feat/x", "dirty": False},
    "recording": {"file": "design/data/sample/recording.json", "name": "sample"},
    "pages": [{"name": "Home", "entry": "/", "order": 1}],
}


def _tar(entries: list[tuple[str, object]]) -> io.BytesIO:
    """A tar.gz of ``(name, bytes | TarInfo-maker)`` entries, in order."""

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for name, content in entries:
            if isinstance(content, bytes):
                info = tarfile.TarInfo(name)
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
            else:
                info = content(name)  # type: ignore[operator]
                archive.addfile(info)
    buf.seek(0)
    return buf


def _manifest(data: dict | None = None) -> tuple[str, bytes]:
    return "manifest.json", json.dumps(data or MANIFEST).encode()


def _kind(kind: bytes, linkname: str = ""):
    def make(name: str) -> tarfile.TarInfo:
        info = tarfile.TarInfo(name)
        info.type = kind
        info.linkname = linkname
        return info

    return make


@pytest.fixture
def dest(tmp_path):
    folder = tmp_path / "staging" / "one"
    folder.mkdir(parents=True)
    return folder


def _nothing_outside(tmp_path, dest) -> None:
    outside = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if dest not in (p, *p.parents))
    assert outside == ["staging"], outside


def test_a_clean_build_unpacks_with_its_size_file_count_and_manifest(dest):
    got = unpack(
        _tar([("./", _kind(tarfile.DIRTYPE)), _manifest(), ("./index.html", b"<p>hi</p>"), ("_next/a.js", b"x" * 10)]),
        dest,
    )
    assert got.files == 3
    assert got.size == len(json.dumps(MANIFEST)) + 9 + 10
    assert got.manifest["$design"] == "sikstack-design-build"
    assert (dest / "index.html").read_bytes() == b"<p>hi</p>"
    assert (dest / "_next" / "a.js").is_file()


@pytest.mark.parametrize(
    ("entry", "said"),
    [
        (("evil", _kind(tarfile.SYMTYPE, "/etc/passwd")), "a symbolic link"),
        (("evil", _kind(tarfile.SYMTYPE, "index.html")), "a symbolic link"),
        (("evil", _kind(tarfile.LNKTYPE, "index.html")), "a hard link"),
        (("evil", _kind(tarfile.CHRTYPE)), "a device"),
        (("evil", _kind(tarfile.FIFOTYPE)), "a pipe"),
    ],
)
def test_a_link_device_or_pipe_is_refused_by_name(tmp_path, dest, entry, said):
    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([_manifest(), ("index.html", b"ok"), entry]), dest)
    assert said in str(refused.value) and "'evil'" in str(refused.value)
    assert not (dest / "evil").exists()
    _nothing_outside(tmp_path, dest)


@pytest.mark.parametrize(
    "name",
    ["/etc/escape", "../escape", "a/../../escape", "a/../escape", "./../escape", "a\\..\\escape", "a/./b"],
)
def test_an_absolute_or_escaping_name_is_refused_and_nothing_lands_outside(tmp_path, dest, name):
    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([_manifest(), (name, b"pwned")]), dest)
    assert repr(name) in str(refused.value)
    assert not (tmp_path / "escape").exists() and not (tmp_path / "staging" / "escape").exists()
    _nothing_outside(tmp_path, dest)


def test_an_entry_named_twice_or_both_file_and_folder_is_refused(dest, tmp_path):
    with pytest.raises(BuildRefused, match="appears twice"):
        unpack(_tar([_manifest(), ("a.txt", b"1"), ("a.txt", b"2")]), dest)
    other = tmp_path / "staging" / "two"
    other.mkdir()
    with pytest.raises(BuildRefused, match="both a file and a folder"):
        unpack(_tar([_manifest(), ("a", b"1"), ("a/b.txt", b"2")]), other)


def test_the_file_cap_names_the_count_and_the_cap(dest, monkeypatch):
    monkeypatch.setattr(settings, "MAX_FILES", 3)
    unpack(_tar([_manifest(), ("index.html", b"1"), ("2", b"2")]), dest)  # exactly the cap
    other = dest.parent / "two"
    other.mkdir()
    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([_manifest(), ("1", b"1"), ("2", b"2"), ("3", b"3")]), other)
    assert str(refused.value) == "the build holds more than 3 files: the cap is 3 files"


def test_the_unpacked_cap_names_the_size_and_the_cap(dest, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UNPACKED_BYTES", 1024 * 1024)
    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([_manifest(), ("big.bin", b"\0" * (1024 * 1024 + 1))]), dest)
    message = str(refused.value)
    assert message.startswith("the build unpacks to at least ") and message.endswith("the cap is 1 MB unpacked")
    assert f"{1024 * 1024 + 1 + len(json.dumps(MANIFEST)):,} bytes" in message
    assert refused.value.status == 413
    assert not (dest / "big.bin").exists()


def test_the_real_caps_are_the_decided_ones():
    assert settings.MAX_UPLOAD_BYTES == 32 * 1024 * 1024
    assert settings.MAX_UNPACKED_BYTES == 100 * 1024 * 1024
    assert settings.MAX_FILES == 10000


def test_no_manifest_or_an_unmarked_one_is_refused(dest, tmp_path):
    with pytest.raises(BuildRefused, match="no manifest.json"):
        unpack(_tar([("index.html", b"ok")]), dest)
    other = tmp_path / "staging" / "two"
    other.mkdir()
    with pytest.raises(BuildRefused, match=r"not marked \$design: sikstack-design-build"):
        unpack(_tar([_manifest({"$design": "something-else"}), ("index.html", b"ok")]), other)
    third = tmp_path / "staging" / "three"
    third.mkdir()
    with pytest.raises(BuildRefused, match="not JSON"):
        unpack(_tar([("manifest.json", b"{nope"), ("index.html", b"ok")]), third)


def test_a_body_that_is_not_a_tar_gz_is_refused(dest):
    with pytest.raises(BuildRefused, match="not a readable tar.gz"):
        unpack(io.BytesIO(b"plainly not gzip"), dest)


@pytest.mark.parametrize(
    ("file", "private"),
    [
        ("design/data/local/acme.json", True),
        ("design/data/sample/recording.json", False),
        ("design/data/sample/../local/acme.json", True),
        ("data/local/acme.json", True),
        (None, False),
    ],
)
def test_a_recording_under_design_data_local_makes_the_build_private(file, private):
    manifest = {**MANIFEST, "recording": {"file": file} if file else {}}
    about = facts(manifest)
    assert about.private is private
    assert (about.commit, about.branch, about.dirty) == ("abc123", "feat/x", False)


# -- the tar headers: every byte the unpacker reads is under a cap ----------------------

_MIB = 1024 * 1024


def _raw_tar(*parts: bytes | tuple[bytes, int]) -> io.BytesIO:
    """A tar.gz written block by block: ``bytes`` as is, ``(block, n)`` as ``n`` copies."""

    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=1) as gz:
        for part in parts:
            if isinstance(part, tuple):
                block, count = part
                step = max(1, _MIB // len(block))
                for start in range(0, count, step):
                    gz.write(block * min(step, count - start))
            else:
                gz.write(part)
        gz.write(b"\0" * 1024)
    buf.seek(0)
    return buf


def _header(kind: bytes, size: int, name: str = "././@LongLink") -> bytes:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.size = size
    return info.tobuf(format=tarfile.GNU_FORMAT)


def _member(name: str, data: bytes = b"", kind: bytes = tarfile.REGTYPE) -> bytes:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.size = len(data)
    padding = b"\0" * (-len(data) % tarfile.BLOCKSIZE)
    return info.tobuf(format=tarfile.USTAR_FORMAT) + data + padding


def _pax(records: dict[str, str], kind: bytes = tarfile.XHDTYPE) -> bytes:
    payload = b"".join(_record(key, value) for key, value in records.items())
    return _header(kind, len(payload), "././@PaxHeader") + payload + b"\0" * (-len(payload) % tarfile.BLOCKSIZE)


def _record(key: str, value: str) -> bytes:
    body = f" {key}={value}\n".encode()
    length = len(body) + 1
    while len(str(length)) + len(body) != length:
        length += 1
    return f"{length}{body.decode()}".encode()


def _a_build() -> tuple[bytes, ...]:
    return (_member("manifest.json", json.dumps(MANIFEST).encode()), _member("index.html", b"<p>hi</p>"))


def _peak(run) -> tuple[object, int]:
    """Run ``run()`` and return what it raised (or returned) and the peak bytes it allocated."""

    tracemalloc.start()
    try:
        try:
            got: object = run()
        except Exception as exc:  # noqa: BLE001 - the test reads what was raised
            got = exc
        return got, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize(
    ("kind", "said"),
    [
        (tarfile.GNUTYPE_LONGNAME, "a long-name (L) header"),
        (tarfile.GNUTYPE_LONGLINK, "a long-link (K) header"),
        (tarfile.XHDTYPE, "a pax (x) header"),
        (tarfile.XGLTYPE, "a global pax (g) header"),
        (tarfile.SOLARIS_XHDTYPE, "a Solaris pax (X) header"),
    ],
)
def test_an_extended_header_over_the_cap_is_refused_before_it_is_read(dest, kind, said):
    size = 64 * _MIB
    archive = _raw_tar(_header(kind, size), (b"\0" * tarfile.BLOCKSIZE, size // tarfile.BLOCKSIZE), *_a_build())
    got, peak = _peak(lambda: unpack(archive, dest))
    assert isinstance(got, BuildRefused), got
    assert str(got) == f"the archive holds {said} of {size:,} bytes: the cap is 64 KB per tar header"
    assert got.status == 413
    assert peak < 4 * _MIB, f"peak {peak:,} bytes"


def test_an_extended_header_under_the_cap_still_unpacks(dest):
    comment = "c" * (60 * 1024)
    got = unpack(_raw_tar(_pax({"comment": comment}), *_a_build()), dest)
    assert got.files == 2


def test_a_chain_of_extended_headers_is_refused(dest):
    chain = _pax({"comment": "x"})
    archive = _raw_tar((chain, 3000), *_a_build())
    got, _ = _peak(lambda: unpack(archive, dest))
    assert isinstance(got, BuildRefused), repr(got)
    assert str(got) == "the archive has more than 4 extended tar headers before one entry: the cap is 4"


def test_global_pax_headers_over_their_cap_are_refused(dest):
    keys = {f"k{i:05d}": "1" for i in range(600)}
    got, _ = _peak(lambda: unpack(_raw_tar(_pax(keys, tarfile.XGLTYPE), *_a_build()), dest))
    assert isinstance(got, BuildRefused), repr(got)
    assert str(got).startswith("the archive's global pax (g) headers hold ")
    assert str(got).endswith("bytes: the cap is 4 KB for all of them")


def test_pax_records_are_not_kept_for_every_entry(dest):
    folders = []
    for n in range(200):
        records = {f"k{n:03d}.{i:04d}": "1" for i in range(3800)}
        folders.append(_pax(records) + _member(f"d{n:03d}", kind=tarfile.DIRTYPE))
    archive = _raw_tar(*folders, *_a_build())
    got, peak = _peak(lambda: unpack(archive, dest))
    assert not isinstance(got, Exception), repr(got)
    assert peak < 16 * _MIB, f"peak {peak:,} bytes"


def test_the_tar_stream_is_capped_once_uncompressed(dest, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UNPACKED_BYTES", _MIB)
    monkeypatch.setattr(unpack_module, "MAX_TAR_OVERHEAD_BYTES", 64 * 1024)
    folders = [_member(f"d{n:04d}", kind=tarfile.DIRTYPE) for n in range(2500)]
    got, _ = _peak(lambda: unpack(_raw_tar(*_a_build(), *folders), dest))
    assert isinstance(got, BuildRefused), repr(got)
    assert str(got) == (
        "the build's tar stream is over 1.1 MB uncompressed: the cap is 1.1 MB (1 MB of files and 64 KB of tar headers)"
    )
    assert got.status == 413


def test_an_old_gnu_sparse_entry_is_refused_before_its_extension_blocks(dest):
    sparse = tarfile.TarInfo("holes")
    sparse.type = tarfile.GNUTYPE_SPARSE
    head = bytearray(sparse.tobuf(format=tarfile.GNU_FORMAT))
    head[482] = 1  # isextended: extension blocks follow
    head[148:156] = b"%06o\0 " % (sum(head[:148]) + sum(head[156:]) + 8 * 32)
    block = bytearray(b"%011o\0%011o\0" % (1, 1) * 21 + b"\0" * 8)
    block[504] = 1
    got, peak = _peak(lambda: unpack(_raw_tar(bytes(head), (bytes(block), 32 * 1024)), dest))
    assert isinstance(got, BuildRefused), repr(got)
    assert str(got) == "the entry 'holes' is a sparse file: a build holds only files and folders"
    assert peak < 4 * _MIB, f"peak {peak:,} bytes"


def test_a_pax_sparse_map_is_bounded_and_refused_with_one_line(dest):
    pax = _pax({"GNU.sparse.major": "1", "GNU.sparse.minor": "0", "GNU.sparse.name": "holes"})
    data = b"99999999\n" + b"1\n" * (8 * _MIB)
    head = tarfile.TarInfo("holes")
    head.size = len(data)
    archive = _raw_tar(pax, head.tobuf(format=tarfile.USTAR_FORMAT), data, *_a_build())
    got, peak = _peak(lambda: unpack(archive, dest))
    assert isinstance(got, BuildRefused), repr(got)
    assert str(got) == "the archive reads more than 512 KB of tar headers before one entry: the cap is 512 KB"
    assert peak < 8 * _MIB, f"peak {peak:,} bytes"


@pytest.mark.parametrize(
    "records",
    [
        {"GNU.sparse.size": "many"},
        {"GNU.sparse.map": "1,x"},
        {"GNU.sparse.major": "1", "GNU.sparse.minor": "0"},
    ],
)
def test_a_malformed_extended_header_is_one_line_not_a_crash(dest, records):
    archive = _raw_tar(_pax(records), _member("holes", b"not a map"), *_a_build())
    got, _ = _peak(lambda: unpack(archive, dest))
    assert isinstance(got, BuildRefused), repr(got)
    assert str(got) in (
        "the upload is not a readable tar.gz archive",
        "the entry 'holes' is a sparse file: a build holds only files and folders",
    )


@pytest.mark.parametrize("fmt", [tarfile.PAX_FORMAT, tarfile.GNU_FORMAT])
def test_deep_long_names_in_pax_or_gnu_headers_still_unpack(dest, fmt):
    deep = "projects/0b5c8f0e-1a2b-4c3d-9e8f-0123456789ab/workspace/agenda/" + "/".join(["segment"] * 30)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=fmt) as archive:
        for name, data in [("manifest.json", json.dumps(MANIFEST).encode()), ("index.html", b"home")] + [
            (f"{deep}/page-{n}.html", b"<p>%d</p>" % n) for n in range(50)
        ]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 1700000000.5
            archive.addfile(info, io.BytesIO(data))
    buf.seek(0)
    got = unpack(buf, dest)
    assert got.files == 52
    assert (dest / deep / "page-7.html").read_bytes() == b"<p>7</p>"


# -- the staging leftovers ----------------------------------------------------------------


def test_leftovers_of_a_dead_upload_are_swept_by_the_next_one(tmp_path):
    staging = tmp_path / "builds" / ".staging"
    dead, live = "a" * 24, "b" * 24
    for name in (dead, live):
        (staging / name / "_next").mkdir(parents=True)
        (staging / name / "_next" / "a.js").write_bytes(b"x")
        (staging / f"{name}.tar.gz").write_bytes(b"x")
    (staging / "keep-me").mkdir()
    long_ago = time.time() - 2 * 3600
    for path in (staging / dead, staging / dead / "_next", staging / f"{dead}.tar.gz"):
        os.utime(path, (long_ago, long_ago))
    folder = staging / ("c" * 24)
    folder.mkdir()
    unpack(_tar([_manifest(), ("index.html", b"ok")]), folder)
    left = sorted(p.name for p in staging.iterdir())
    assert left == sorted([live, f"{live}.tar.gz", "keep-me", "c" * 24]), left


def test_a_negative_size_from_a_pax_header_is_refused(dest):
    archive = _raw_tar(_pax({"size": "-1"}), _member("neg.bin", b"abc"), *_a_build())
    with pytest.raises(BuildRefused, match="the entry 'neg.bin' has a negative size"):
        unpack(archive, dest)


# -- the pages: every entry the manifest names must answer on the design host -----------------

_FIX = 'a page\'s file sits at <route>.html or <route>/index.html (Next: output "export"), and its "entry" is that route'


def _pages(entries: list[str], **extra) -> tuple[str, bytes]:
    return _manifest({**MANIFEST, "pages": [{"name": e, "entry": e, "order": n} for n, e in enumerate(entries, 1)], **extra})


def test_a_platform_layout_build_is_accepted(dest):
    got = unpack(
        _tar([
            _pages(["/", "/system/"]),
            ("index.html", b"home"),
            ("system/index.html", b"system"),
            ("404.html", b"missing"),
        ]),
        dest,
    )
    assert got.files == 4


def test_a_next_export_html_layout_build_is_accepted(dest):
    got = unpack(
        _tar([
            _pages(
                ["/", "/brands", "/brands/lantern", "/service/design", "/brands/%24slug"],
                options={"entry": "/options", "directions": [{"key": "a", "label": "A", "entry": "/options?direction=a"}]},
            ),
            ("index.html", b"home"),
            ("brands.html", b"brands"),
            ("brands/__next.brands.__PAGE__.txt", b"rsc"),
            ("brands/lantern.html", b"brand"),
            ("brands/lantern/__next.brands.$d$slug.txt", b"rsc"),
            ("brands/$slug.html", b"dollar"),
            ("service/design.html", b"design"),
            ("options.html", b"options"),
        ]),
        dest,
    )
    assert got.files == 9


def _refusal(dest, *entries: tuple[str, object]) -> str:
    """The one line an upload of these files is refused with, whatever its manifest holds."""

    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([*entries, ("index.html", b"home")]), dest)
    line = str(refused.value)
    assert refused.value.status == 400
    assert len(line) < 300 and "\n" not in line and line.isprintable(), line
    return line


def test_an_entry_the_host_would_not_find_is_refused_with_the_fix(dest):
    line = _refusal(dest, _pages(["/", "/brands", "/brands/x", "/system/"]), ("brands/x/page.html", b"x"))
    assert line == f"the page /brands has no file in the build: {_FIX} (+2 more)"


def test_the_options_page_and_its_directions_are_checked_too(tmp_path, dest):
    direction = {"key": "a", "label": "A", "entry": "/options/?direction=a"}
    line = _refusal(dest, _pages(["/"], options={"entry": "/options/", "directions": [direction]}))
    assert line == f"the options page /options/ has no file in the build: {_FIX} (+1 more)"
    other = tmp_path / "staging" / "two"
    other.mkdir()
    options = {"entry": "/", "directions": [{**direction, "entry": "/nope/?direction=a"}]}
    assert _refusal(other, _pages(["/system"], options=options), ("system.html", b"s")) == (
        f"the direction /nope/?direction=a has no file in the build: {_FIX}"
    )


def test_many_or_long_missing_entries_stay_one_line_under_300_characters(dest):
    line = _refusal(dest, _pages(["/"] + [f"/brands/{'x' * 200}-{n}" for n in range(40)]))
    assert line.startswith("the page /brands/xxx") and line.endswith(" (+39 more)")


@pytest.mark.parametrize("entry", ["/folder", "/a%00b"])
def test_an_entry_that_is_not_a_file_is_refused(dest, entry):
    line = _refusal(dest, _pages(["/", entry]), ("folder.html/inner.txt", b"in"))
    assert line == f"the page {entry} has no file in the build: {_FIX}"


@pytest.mark.parametrize("entry", ["/../outside.html", "/%2e%2e/outside", "/./brands", "/nope/../brands", "/system/."])
def test_an_entry_a_browser_would_rewrite_is_refused(tmp_path, dest, entry):
    (tmp_path / "staging" / "outside.html").write_text("outside")
    line = _refusal(dest, _pages(["/", entry]), ("brands.html", b"brands"), ("system/index.html", b"system"))
    assert line == f'the page {entry} has a "." or ".." part in its "entry", which a browser rewrites: write the path it leads to'


#: What each page and state must say, and a page that says it all.
_ORDER = 'write "order", a whole number from 1, beside each page\'s "entry" and each state\'s "key", in the order to look at them'
_HOME = {"name": "Home", "entry": "/", "order": 1}
_SYSTEM = {"name": "System", "entry": "/system/", "order": 2}
_STATES = [{"key": "empty", "label": "Empty", "order": 1}, {"key": "full", "label": "Full", "order": 2}]
_CALM = {"key": "calm", "label": "Calm", "entry": "/options/?direction=calm"}


def _with_state(**over) -> dict:
    return {"pages": [_HOME, {**_SYSTEM, "states": [_STATES[0], {**_STATES[1], **over}]}]}


def _without(item: dict, key: str) -> dict:
    return {k: v for k, v in item.items() if k != key}


#: A manifest the viewer cannot work with, and what its refusal says. Most were stored with a 201 before.
_UNUSABLE = {
    # the order
    "a page without order": ({"pages": [_HOME, _without(_SYSTEM, "order")]}, f'the page /system/ has no "order": {_ORDER}'),
    "a state without order": (_with_state(order=None), f'the state full of the page /system/ has no "order": {_ORDER}'),
    "no order anywhere": (
        {"pages": [_without(_HOME, "order"), {**_without(_SYSTEM, "order"), "states": [_without(x, "order") for x in _STATES]}]},
        f'the page / has no "order": {_ORDER} (+3 more)',
    ),
    "two pages with one order": (
        {"pages": [_HOME, {**_SYSTEM, "order": 1}]},
        'the pages / and /system/ have the same "order", 1: give each its own number',
    ),
    "two states with one order": (
        _with_state(order=1), 'the states empty and full of the page /system/ have the same "order", 1: give each its own number',
    ),
    "order zero": ({"pages": [{**_HOME, "order": 0}]}, f'the "order" of the page / is no whole number from 1: {_ORDER}'),
    "order as text": ({"pages": [{**_HOME, "order": "1"}]}, f'the "order" of the page / is no whole number from 1: {_ORDER}'),
    "order a fraction": (_with_state(order=1.5), f'the "order" of the state full of the page /system/ is no whole number from 1: {_ORDER}'),
    "order true": ({"pages": [{**_HOME, "order": True}]}, "is no whole number from 1"),
    # the entries
    "a query": ({"pages": [_HOME, {**_SYSTEM, "entry": "/system/?direction=a"}]}, 'has a "?" or a "#" in its "entry": write its path alone, /system/,'),
    "a fragment": ({"pages": [_HOME, {**_SYSTEM, "entry": "/system/#top"}]}, 'has a "?" or a "#" in its "entry": write its path alone, /system/,'),
    "two slashes": ({"pages": [_HOME, {**_SYSTEM, "entry": "//system/"}]}, 'the page //system/: its "entry" is no path on the build\'s host: start it with one "/"'),
    "no slash": ({"pages": [_HOME, {**_SYSTEM, "entry": "system/"}]}, 'the page system/: its "entry" is no path on the build\'s host'),
    "a query alone": ({"pages": [_HOME, {**_SYSTEM, "entry": "?state=a"}]}, 'the page ?state=a: its "entry" is no path on the build\'s host'),
    "an entry that is a number": ({"pages": [_HOME, {**_SYSTEM, "entry": 5}]}, 'pages[1] in manifest.json has no "entry"'),
    "no entry": ({"pages": [_HOME, _without(_SYSTEM, "entry")]}, 'pages[1] in manifest.json has no "entry"'),
    "too long": ({"pages": [_HOME, {**_SYSTEM, "states": [{"key": "k" * 2048, "label": "K", "order": 1}]}]}, "the page /system/ is over 2,048 characters as the review frame's address"),
    "a space at the end": ({"pages": [_HOME, {**_SYSTEM, "entry": "/system/ "}]}, 'the page /system/  has a space at the end of its "entry"'),
    # the pages
    "a null page": ({"pages": [_HOME, None]}, "pages[1] in manifest.json is not an object"),
    "pages as an object": ({"pages": {"home": _HOME}}, '"pages" in manifest.json is not a list'),
    "two pages at one address": ({"pages": [_HOME, _SYSTEM, {**_SYSTEM, "order": 3}]}, "the pages /system/ and /system/ are one address"),
    "one address with and without its slash": ({"pages": [_HOME, _SYSTEM, {**_SYSTEM, "entry": "/system", "order": 3}]}, "the pages /system/ and /system are one address"),
    "a name that is no text": ({"pages": [{**_HOME, "name": {"en": "Home"}}]}, 'the "name" of the page / is not text'),
    "a route that is no text": ({"pages": [{**_HOME, "route": 5}]}, 'the "route" of the page / is not text'),
    # the states
    "states as strings": ({"pages": [_HOME, {**_SYSTEM, "states": ["empty", "full"]}]}, 'states[0] of the page /system/ is not an object: write {"key", "label", "order"} there (+1 more)'),
    "states as an object": ({"pages": [_HOME, {**_SYSTEM, "states": {"empty": "Empty"}}]}, '"states" of the page /system/ is not a list'),
    "a state without a label": (_with_state(label=None), 'the state full of the page /system/ has no "label": write there what a reviewer reads'),
    "a state with a blank label": (_with_state(label="  "), 'the state full of the page /system/ has no "label"'),
    "a state without a key": (_with_state(key=None), 'states[1] of the page /system/ has no "key"'),
    "a state twice": (_with_state(key="empty"), "the page /system/ has the state empty twice"),
    # the options page
    "options as text": ({"pages": [_HOME], "options": "x"}, '"options" in manifest.json is not an object'),
    "options without an entry": ({"pages": [_HOME], "options": {"directions": [_CALM]}}, '"options" in manifest.json has no "entry"'),
    "options with a query": ({"pages": [_HOME], "options": {"entry": "/options/?direction=calm", "directions": [_CALM]}}, 'the options page /options/?direction=calm has a "?"'),
    "options without directions": ({"pages": [_HOME], "options": {"entry": "/options/"}}, 'the options page /options/ has no "directions"'),
    "options with no direction": ({"pages": [_HOME], "options": {"entry": "/options/", "directions": []}}, 'the options page /options/ has no "directions"'),
    "a direction without a label": ({"pages": [_HOME], "options": {"entry": "/options/", "directions": [_without(_CALM, "label")]}}, 'directions[0] of the options page /options/ has no "label"'),
    "a direction without a file": ({"pages": [_HOME], "options": {"entry": "/options/", "directions": [{**_CALM, "entry": "/nope/"}]}}, "the direction /nope/ has no file in the build"),
    "a direction that is a page": ({"pages": [_HOME, _SYSTEM], "options": {"entry": "/options/", "directions": [{**_CALM, "entry": "/system/?direction=calm"}]}}, "the direction /system/?direction=calm is also the page /system/"),
    "a direction twice": ({"pages": [_HOME], "options": {"entry": "/options/", "directions": [_CALM, _CALM]}}, "the options page /options/ has the direction calm twice"),
    # the round
    "a round as text": ({"pages": [_HOME], "round": "r"}, '"round" in manifest.json is not an object'),
    "a round of a page the build lacks": ({"pages": [_HOME], "round": {"pages": ["/", "/gone/"]}}, "the round names /gone/, which is no page of the build"),
    "a round of a state the page lacks": ({**_with_state(), "round": {"pages": ["/system/"], "states": {"/system/": ["gone"]}}}, "the round names the state gone of the page /system/"),
    # what the database cannot hold, anywhere in the file
    "a NUL": ({"pages": [_HOME], "recording": {"name": "a\x00b"}}, "manifest.json holds a NUL or half a surrogate pair at recording.name"),
    "half a surrogate pair": ({"pages": [{**_HOME, "reads": ["x", "\ud800"]}]}, "manifest.json holds a NUL or half a surrogate pair at pages[0].reads[1]"),
    "a NUL in a name": ({"pages": [_HOME], "extra": {"a\x00": 1}}, "manifest.json holds a NUL or half a surrogate pair in a name at extra.a"),
    "a number that is not finite": ({"pages": [_HOME], "built": float("inf")}, "manifest.json holds a number that is not finite at built"),
}


@pytest.mark.parametrize("name", _UNUSABLE)
def test_a_manifest_the_viewer_cannot_work_with_is_refused_naming_the_fault_and_the_fix(dest, name):
    manifest, said = _UNUSABLE[name]
    files = [("system/index.html", b"system"), ("options/index.html", b"options")]
    line = _refusal(dest, _manifest({**_without(MANIFEST, "pages"), **manifest}), *files)
    assert said in line, line


def _directed(entry: str, *directions: str) -> dict:
    items = [{"key": f"d{n}", "label": "D", "entry": d} for n, d in enumerate(directions)]
    return {**MANIFEST, "pages": [_HOME], "options": {"entry": entry, "directions": items}}


def test_an_options_page_or_a_direction_over_the_limit_is_refused_and_at_it_taken():
    files = {"index.html", "options/index.html", "a" * 700 + "/index.html"}
    limit = pages.MAX_NEXT
    for over in (1, 100):
        direction = "/options/?direction=".ljust(limit + over, "a")
        line = refusal(_directed("/options/", direction), files)
        assert line == (
            f'the direction /options/?direction={"a" * 21}... has an "entry" of {limit + over:,} characters, over the '
            "2,048 an address may have: shorten it"
        )
    assert refusal(_directed("/options/", "/options/?direction=".ljust(limit, "a")), files) is None
    # As the browser counts: a character past the basic plane is two.
    emoji = "/options/?direction=" + "\U0001f600" * ((limit - 20) // 2)
    assert refusal(_directed("/options/", emoji), files) is None
    assert "of 2,049 characters" in refusal(_directed("/options/", emoji + "a"), files)
    # Written out in escapes, an options page of 702 characters is over it too.
    at = "/" + "%61" * 672 + "a" * 28 + "/"
    long = at.replace("a" * 28, "%61" * 28)
    assert len(at) <= limit < len(long)
    assert refusal(_directed(at, "/options/"), files) is None
    line = refusal(_directed(long, "/options/"), files)
    assert line.startswith("the options page /%61") and 'has an "entry" of 2,102 characters' in line and len(line) < 300
    # What was stored before still opens.
    assert read(_directed(long, "/options/?direction=".ljust(9000, "a"))).options.directions


@pytest.mark.parametrize("entry", ["/my%20page/", "/my page/", "/100%25/", "/%ED%95%9C%EA%B8%80/", "/한글/", "/plain", "/plain/"])
def test_an_entry_is_taken_encoded_or_plain(entry):
    files = {"my page/index.html", "100%/index.html", "한글/index.html", "plain/index.html"}
    assert refusal({**MANIFEST, "pages": [{**_SYSTEM, "entry": entry, "states": _STATES}]}, files) is None


@pytest.mark.parametrize("raw", [
    b'{"a": ' + b"9" * 5000 + b"}",  # more digits than Python reads
    b"[" * 200_000 + b"]" * 200_000,
    b'{"a": "\xff"}',
])
def test_a_manifest_the_server_cannot_parse_is_refused_as_no_json(dest, raw):
    assert "is not JSON" in _refusal(dest, ("manifest.json", raw))


def test_a_manifest_nested_too_deep_is_refused(dest):
    deep: object = 1
    for _ in range(200):
        deep = [deep]
    assert "nested over 64 deep" in _refusal(dest, _manifest({**MANIFEST, "extra": deep}))


@pytest.mark.parametrize("over", [{"pages": None}, {"pages": []}, {"options": None}, {"round": None}, {"round": {"pages": []}}])
def test_a_manifest_that_lists_nothing_there_is_taken(dest, over):
    assert unpack(_tar([_manifest({**MANIFEST, **over}), ("index.html", b"home")]), dest).files == 2


def test_the_manifest_refusals_still_come_first(dest):
    with pytest.raises(BuildRefused, match=r"not marked \$design"):
        unpack(_tar([_manifest({"$design": "nope", "pages": [{"entry": "/gone"}]}), ("index.html", b"ok")]), dest)


# -- the page check's cost: bounded by the manifest cap whatever ``pages`` holds ---------------
# Each case is one upload under every cap. The check makes no filesystem call, so its work is
# linear in the manifest's bytes. The cases held to the ceiling take 0.1 to 0.5 s each on a
# laptop; a shared CI runner took 2.1 s for one that takes 0.44 s there, about five times as long.
# The ceiling is not a speed target: it is there to catch a check whose cost explodes, as a
# lookup per entry did (37 s for the first case).

_CEILING_S = 10.0


def _timed_unpack(dest, manifest: dict, *files: tuple[str, bytes]):
    data = json.dumps(manifest, separators=(",", ":")).encode()
    assert len(data) <= settings.MAX_MANIFEST_BYTES
    archive = _tar([("manifest.json", data), ("index.html", b"home"), *files])
    started = time.perf_counter()
    try:
        got: object = unpack(archive, dest)
    except BuildRefused as exc:
        got = exc
    return got, time.perf_counter() - started


def _fill(make) -> list[dict]:
    """``{"entry": make(n)}`` for n = 0, 1, ... while the manifest stays under its cap."""

    out: list[dict] = []
    size = len(json.dumps({**MANIFEST, "pages": []}, separators=(",", ":"))) + 64
    while True:
        item = {"entry": make(len(out)), "order": len(out) + 1}
        size += len(json.dumps(item, separators=(",", ":"))) + 1
        if size > settings.MAX_MANIFEST_BYTES:
            return out
        out.append(item)


def test_a_full_manifest_of_distinct_missing_entries_is_refused_quickly_in_one_line(dest):
    entries = _fill(lambda n: f"/{n:x}")
    assert len(entries) > 50_000
    got, took = _timed_unpack(dest, {**MANIFEST, "pages": entries})
    assert isinstance(got, BuildRefused) and got.status == 400
    line = str(got)
    assert line == f"the page /0 has no file in the build: {_FIX} (+{len(entries) - 1:,} more)"
    assert len(line) < 300 and "\n" not in line
    assert took < _CEILING_S, f"the page check took {took:.1f}s"


def test_a_full_manifest_of_states_without_an_order_is_refused_quickly_in_one_line(dest):
    states = [{"key": f"{n:x}", "label": "L"} for n in range(60_000)]
    got, took = _timed_unpack(dest, {**MANIFEST, "pages": [{**_HOME, "states": states}]})
    assert str(got) == f'the state 0 of the page / has no "order": {_ORDER} (+59,999 more)'
    assert took < _CEILING_S, f"the check took {took:.1f}s"


def test_a_hundred_thousand_copies_of_one_page_are_refused_quickly(dest):
    got, took = _timed_unpack(dest, {**MANIFEST, "pages": [{"entry": "/"}] * 100_000})
    assert isinstance(got, BuildRefused) and str(got).endswith("(+199,998 more)"), got
    assert took < _CEILING_S, f"the page check took {took:.1f}s"


def test_one_entry_of_a_million_segments_is_refused_quickly(dest):
    deep = "/" + "a/" * ((settings.MAX_MANIFEST_BYTES - 4096) // 2) + "end"
    got, took = _timed_unpack(dest, {**MANIFEST, "pages": [_HOME, {"entry": deep, "order": 2}]})
    assert isinstance(got, BuildRefused)
    assert str(got) == f"the page {'/a' * 20}/... has no file in the build: {_FIX} (+1 more)"
    assert took < _CEILING_S, f"the page check took {took:.1f}s"


def test_many_deep_missing_entries_are_refused_quickly(dest):
    entries = _fill(lambda n: "/" + "a/" * 500 + f"{n}")
    assert len(entries) > 1_500
    got, took = _timed_unpack(dest, {**MANIFEST, "pages": entries})
    assert isinstance(got, BuildRefused) and str(got).endswith(" more)")
    assert len(str(got)) < 300
    assert took < _CEILING_S, f"the page check took {took:.1f}s"


def test_many_pages_of_one_deep_folder_are_accepted_quickly(dest):
    folder = "a/" * 200  # deep, yet under macOS's 1024-byte PATH_MAX once under tmp_path
    names = [f"{folder}{n}" for n in range(1_500)]
    entries = [{"entry": f"/{name}", "order": n} for n, name in enumerate(names, 1)]
    got, took = _timed_unpack(dest, {**MANIFEST, "pages": entries}, *((f"{name}.html", b"deep") for name in names))
    assert not isinstance(got, BuildRefused), got


# -- a name the filesystem refuses: one refusal naming the entry, never a 500 -------------------


@pytest.mark.parametrize(
    "name",
    [
        "x" * 300 + ".html",  # a file name over NAME_MAX (255 bytes on Linux and macOS)
        "y" * 300 + "/page.html",  # a folder name over it
    ],
)
def test_a_name_the_filesystem_refuses_is_one_refusal_naming_the_entry(dest, name):
    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([_manifest(), ("index.html", b"home"), (name, b"long")]), dest)
    line = str(refused.value)
    assert refused.value.status == 400
    assert line.startswith(f"the entry '{name[:40]}") and "could not be written" in line, line
    assert "\n" not in line


def test_a_path_too_long_under_the_staging_folder_is_one_refusal(tmp_path):
    # Each part is short, but the whole path under the staging folder is over the OS's limit
    # (1024 bytes on macOS, 4096 on Linux): the staging folder itself sits deep here.
    deep = tmp_path
    while len(str(deep)) < 4096 - 400:
        deep = deep / ("s" * 200)
        try:
            deep.mkdir()
        except OSError:  # macOS: past PATH_MAX already
            deep = deep.parent
            break
    name = "a/" * 200 + "page.html"  # 409 characters, under MAX_PATH_CHARS
    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([_manifest(), ("index.html", b"home"), (name, b"deep")]), deep)
    assert str(refused.value).startswith("the entry 'a/a/") and "could not be written" in str(refused.value)


def test_any_os_error_writing_an_entrys_name_is_one_refusal(dest, monkeypatch):
    real_open = os.open

    def refusing_open(path, *args, **kwargs):
        if str(path).endswith("refused.html"):
            raise OSError(errno.EILSEQ, "Illegal byte sequence")  # EILSEQ: a name the filesystem will not store
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(unpack_module.os, "open", refusing_open)
    with pytest.raises(BuildRefused) as refused:
        unpack(_tar([_manifest(), ("index.html", b"home"), ("refused.html", b"x")]), dest)
    assert str(refused.value) == "the entry 'refused.html' could not be written: Illegal byte sequence"


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EMFILE, errno.EACCES, errno.EIO])
def test_a_fault_of_the_servers_own_is_never_the_builds(dest, monkeypatch, code):
    # A full disk, no file handle left, a folder it may not write: no refusal of the build, whichever write meets it.
    real_open = os.open

    def failing_open(path, *args, **kwargs):
        if str(path).endswith("page.html"):
            raise OSError(code, os.strerror(code))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(unpack_module.os, "open", failing_open)
    with pytest.raises(OSError) as raised:
        unpack(_tar([_manifest(), ("index.html", b"home"), ("page.html", b"x")]), dest)
    assert raised.value.errno == code and not isinstance(raised.value, BuildRefused)
