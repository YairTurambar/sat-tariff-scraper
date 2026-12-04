from io import StringIO

from rich.console import Console

from sat_tariff.progress import RunProgress


def test_progress_tracks_batches_and_excludes_captcha_time_from_eta():
    clock = {"now": 0.0}
    output = StringIO()
    console = Console(file=output, width=160, force_terminal=False)
    with RunProgress(4, console=console, monotonic=lambda: clock["now"]) as progress:
        assert progress.eta() == "calculando"
        progress.set_batch(1, 2)
        clock["now"] = 10
        progress.advance()
        assert progress.eta() == "0m 30s"

        progress.pause()
        assert progress.eta() == "en pausa (CAPTCHA)"
        clock["now"] = 1010
        progress.resume()
        assert progress.eta() == "0m 30s"

        progress.set_batch(2, 2)
        clock["now"] = 1020
        progress.advance()
        assert progress.eta() == "0m 20s"
        clock["now"] = 1030
        progress.advance()
        clock["now"] = 1040
        progress.advance()
        assert progress.eta() == "0m 00s"

    text = output.getvalue()
    assert "4/4" in text
    assert "lote 2/2" in text
    assert "ETA" in text
    assert "\x1b[" not in text


def test_progress_formats_large_counts_and_hours():
    output = StringIO()
    console = Console(file=output, width=160, force_terminal=False)
    clock = {"now": 0.0}
    with RunProgress(7598, console=console, monotonic=lambda: clock["now"]) as progress:
        progress.processed = 1239
        clock["now"] = 1240 * 4
        progress.set_batch(3, 16)
        progress.advance()
        assert progress.eta() == "7h 03m"
    assert "1,240/7,598" in output.getvalue()
    assert "lote 3/16" in output.getvalue()


def test_redirected_progress_emits_periodic_plain_text_snapshots():
    output = StringIO()
    clock = {"now": 0.0}
    console = Console(file=output, width=160, force_terminal=False)
    with RunProgress(3, console=console, monotonic=lambda: clock["now"]) as progress:
        clock["now"] = 31
        progress.advance()
        assert "1/3" in output.getvalue()
        assert "ETA" in output.getvalue()
    assert "\x1b[" not in output.getvalue()
