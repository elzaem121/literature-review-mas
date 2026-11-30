"""Per-field retrieval queries in extraction prompt order."""

from typing import Literal

FieldName = Literal["method", "dataset", "task", "main_findings", "limitations"]

FIELD_ORDER: tuple[FieldName, ...] = (
    "method",
    "dataset",
    "task",
    "main_findings",
    "limitations",
)

FIELD_QUERIES: dict[FieldName, str] = {
    "method": (
        "research method methodology study design approach qualitative quantitative "
        "mixed methods theoretical conceptual literature review"
    ),
    "dataset": (
        "data dataset data source participants sample corpus interviews survey "
        "observation experiment field data documents research population"
    ),
    "task": ("research objective aim purpose research question analytical focus task contribution"),
    "main_findings": ("main findings results conclusions key outcomes implications contribution"),
    "limitations": "limitations weaknesses constraints future work study limitations",
}
