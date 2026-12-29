"""The PDF reader comparison script (T08, ADR-0006)."""

from scripts.compare_pdf_readers import READERS, compare, markdown_table


def test_comparison_runs_on_two_documents_and_reports_every_metric() -> None:
    results = compare(limit=2)

    assert [r.reader for r in results] == list(READERS)
    for result in results:
        assert result.documents == 2
        assert 0 <= result.value_recall <= 1
        assert 0 <= result.line_item_integrity <= 1
        assert 0 <= result.column_separation <= 1
        assert result.average_chars > 0
        assert result.median_ms >= 0

    table = markdown_table(results)
    header = table.splitlines()[0]
    for column in (
        "Value recall",
        "Line-item integrity",
        "Column separation",
        "Average characters",
        "Median time per document",
    ):
        assert column in header


def test_chosen_reader_is_lossless_on_the_sample() -> None:
    chosen = next(r for r in compare(limit=2) if "squeezed" in r.reader)

    assert chosen.value_recall == 1
    assert chosen.line_item_integrity == 1
    assert chosen.column_separation == 1
