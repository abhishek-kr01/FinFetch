import pytest
from pydantic import ValidationError

from finfetch.ai.presentation import Citation, Figure, Presentation


def test_source_refs_and_chart_compatibility() -> None:
    source = Citation(id="verified", label="Synthetic", details="Observed data")
    row = Figure(
        label="2024-07-03",
        value="123.450001",
        unit="USD",
        scope="historical",
        refs=["verified"],
    )
    later = row.model_copy(update={"label": "2024-07-05", "value": "124.000001"})
    chart = Presentation(
        kind="chart", title="Historical prices", rows=[row, later], citations=[source]
    )
    assert chart.rows[0].value == "123.450001"
    with pytest.raises(ValidationError):
        Presentation(
            kind="table",
            title="Invalid",
            rows=[row.model_copy(update={"refs": ["invented"]})],
            citations=[source],
        )
    with pytest.raises(ValidationError):
        Presentation(
            kind="chart",
            title="Invalid",
            rows=[row, later.model_copy(update={"unit": "INR"})],
            citations=[source],
        )
    with pytest.raises(ValidationError):
        Presentation(
            kind="chart", title="Invalid", rows=[later, row], citations=[source]
        )
    with pytest.raises(ValidationError):
        Figure(label="Fake", value="NaN", unit="USD", scope="", refs=["verified"])
