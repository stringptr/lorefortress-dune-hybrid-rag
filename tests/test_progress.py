from scripts import progress


def test_bar_reports_processed_total(capsys):
    progress.configure(True)
    assert list(progress.bar([1, 2], total=2, desc="t")) == [1, 2]
    assert "2/2" in capsys.readouterr().err


def test_quiet_disables_output(capsys):
    progress.configure(False)
    try:
        assert list(progress.bar([1], total=1, desc="t")) == [1]
        assert capsys.readouterr().err == ""
    finally:
        progress.configure(True)
