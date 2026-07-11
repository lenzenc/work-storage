"""One-off generator for the synthetic sample documents in samples/.

These are NOT real financial documents -- they're small, clearly-labeled
synthetic PDFs used to exercise the upload/version/download/audit flows.
Re-run with `uv run python scripts/generate_samples.py` if you want to
regenerate them.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"

styles = getSampleStyleSheet()


def _doc(path: Path, title: str, rows: list[list[str]], footnote: str) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=LETTER, topMargin=0.9 * inch, bottomMargin=0.9 * inch)
    story = [
        Paragraph("SYNTHETIC DOCUMENT -- for functional testing only, not a real financial record", styles["Italic"]),
        Spacer(1, 14),
        Paragraph(title, styles["Title"]),
        Spacer(1, 16),
    ]
    table = Table(rows, colWidths=[2.4 * inch, 3.6 * inch])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, "#999999"),
                ("BACKGROUND", (0, 0), (0, -1), "#eeeeee"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 20))
    story.append(Paragraph(footnote, styles["Normal"]))
    doc.build(story)
    print(f"wrote {path}")


def main() -> None:
    SAMPLES_DIR.mkdir(exist_ok=True)

    _doc(
        SAMPLES_DIR / "acct_statement_2026Q1.pdf",
        "Brokerage Account Statement -- 2026 Q1",
        [
            ["Household", "HH-1001"],
            ["Account #", "XXXX-4471"],
            ["Statement Period", "Jan 1, 2026 - Mar 31, 2026"],
            ["Beginning Balance", "$412,300.00"],
            ["Ending Balance", "$421,955.10"],
            ["Advisor", "J. Alvarez, CFP"],
        ],
        "This is version 1 of this document. A corrected version (v2) is provided as "
        "acct_statement_2026Q1_corrected.pdf to exercise the version-upload flow.",
    )

    _doc(
        SAMPLES_DIR / "acct_statement_2026Q1_corrected.pdf",
        "Brokerage Account Statement -- 2026 Q1 (CORRECTED)",
        [
            ["Household", "HH-1001"],
            ["Account #", "XXXX-4471"],
            ["Statement Period", "Jan 1, 2026 - Mar 31, 2026"],
            ["Beginning Balance", "$412,300.00"],
            ["Ending Balance", "$422,140.55  (corrected -- dividend reclass)"],
            ["Advisor", "J. Alvarez, CFP"],
        ],
        "This is a corrected re-issue of acct_statement_2026Q1.pdf. Upload this as v2 "
        "of the same logical document -- v1 remains intact and independently downloadable.",
    )

    _doc(
        SAMPLES_DIR / "w9_johndoe.pdf",
        "Form W-9 (Synthetic) -- Request for Taxpayer Identification",
        [
            ["Household", "HH-1001"],
            ["Name", "John Doe"],
            ["Business name", "N/A"],
            ["Federal tax classification", "Individual"],
            ["TIN (synthetic)", "XXX-XX-1234"],
            ["Date signed", "2026-01-15"],
        ],
        "Synthetic W-9 for testing document uploads that are not account statements.",
    )

    _doc(
        SAMPLES_DIR / "risk_questionnaire.pdf",
        "Investor Risk Tolerance Questionnaire (Synthetic)",
        [
            ["Household", "HH-1002"],
            ["Respondent", "Priya Natarajan"],
            ["Time horizon", "15+ years"],
            ["Risk tolerance score", "72 / 100 (Growth)"],
            ["Liquidity needs", "Low"],
            ["Completed", "2026-02-03"],
        ],
        "Synthetic risk questionnaire for a second household (HH-1002), used to exercise "
        "household-scoping tests (HH-1001 documents must never appear under HH-1002).",
    )


if __name__ == "__main__":
    main()
