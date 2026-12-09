from scripts import stats


def test_disk_size_ignores_sparse_holes(tmp_path):
    path = tmp_path / "sparse.bin"
    with path.open("wb") as handle:
        handle.seek(8 * 1024 * 1024)
        handle.write(b"x")
    assert path.stat().st_size > 8 * 1024 * 1024
    assert stats._disk_size(path) < path.stat().st_size


def test_disk_size_sums_nested_files(tmp_path):
    nested = tmp_path / "store" / "0"
    nested.mkdir(parents=True)
    (nested / "a.bin").write_bytes(b"a" * 4096)
    (nested / "b.bin").write_bytes(b"b" * 4096)
    assert stats._disk_size(tmp_path / "store") >= 8192
    assert stats._disk_size(tmp_path / "missing") == 0
