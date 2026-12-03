import pytest

from sat_tariff.validation.input_validator import InputValidationError, validate_hs_code_file, validate_hs_codes


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_file_preserves_first_code_with_or_without_bom(tmp_path, encoding):
    path = tmp_path / "codes.txt"
    path.write_text("0101210000\n0101290000\n", encoding=encoding)

    result = validate_hs_code_file(path)

    assert [entry.normalized_code for entry in result.entries] == ["0101210000", "0101290000"]
    assert result.suspicious_codes == []
    assert result.total_lines == 2


@pytest.mark.parametrize("content", [
    "0101210000\n".encode("utf-16"),
    b"0101210000\n\xff\n",
])
def test_file_decode_error_explains_required_encoding(tmp_path, content):
    path = tmp_path / "codes.txt"
    path.write_bytes(content)

    with pytest.raises(InputValidationError, match="UTF-8") as error:
        validate_hs_code_file(path)

    assert str(path) in str(error.value)
    assert "BOM" in str(error.value)
    assert isinstance(error.value.__cause__, UnicodeDecodeError)


@pytest.mark.parametrize("code", ["0101\u00b2", "\u0661\u0662\u0663\u0664\u0665\u0666"])
@pytest.mark.parametrize("policy", ["skip", "process"])
def test_non_ascii_digits_are_suspicious(code, policy):
    result = validate_hs_codes([code, "0101210000"], invalid_policy=policy)

    assert result.suspicious_codes == [code]
    if policy == "skip":
        assert [entry.normalized_code for entry in result.entries] == ["0101210000"]
    else:
        assert result.entries[0].normalized_code == code
        assert result.entries[0].is_suspicious is True
    assert result.entries[-1].is_suspicious is False


def test_accepts_one_line_boundary():
    result = validate_hs_codes(["0001"])
    assert [entry.raw_code for entry in result.entries] == ["0001"]


def test_accepts_five_hundred_lines_boundary():
    lines = [f"{index:04d}" for index in range(500)]
    result = validate_hs_codes(lines)
    assert len(result.entries) == 500


def test_rejects_zero_lines():
    try:
        validate_hs_codes([])
    except InputValidationError as exc:
        assert "at least 1" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected validation error")


def test_rejects_more_than_five_hundred_lines():
    lines = [f"{index:04d}" for index in range(501)]
    try:
        validate_hs_codes(lines)
    except InputValidationError as exc:
        assert "maximum of 500" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected validation error")


def test_preserves_leading_zeroes_and_dedupes_duplicates():
    result = validate_hs_codes(["0012", "0012", "00001234"])
    assert [entry.raw_code for entry in result.entries] == ["0012", "00001234"]
    assert result.duplicate_codes == ["0012"]


def test_suspicious_format_skipped_when_policy_skip():
    result = validate_hs_codes(["12AB", "1234"], invalid_policy="skip")
    assert [entry.raw_code for entry in result.entries] == ["1234"]
    assert result.suspicious_codes == ["12AB"]


def test_suspicious_format_processed_when_policy_process():
    result = validate_hs_codes(["12AB", "1234"], invalid_policy="process")
    assert [entry.raw_code for entry in result.entries] == ["12AB", "1234"]
    assert result.entries[0].is_suspicious is True
