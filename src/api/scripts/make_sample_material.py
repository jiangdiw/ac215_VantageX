"""Generate the synthetic sample PDF used to test the web app's PDF text extraction (src/frontend/src/lib/pdf-text.test.ts).

Usage (src/api):  uv run --group dev python scripts/make_sample_material.py
Writes ../../data/sample/materials/sample_lab_notes.pdf (synthetic text, safe to commit).
"""
from pathlib import Path

from fpdf import FPDF

PAGES = [
    (
        "Lab notes: LLM-as-judge reliability (synthetic sample)",
        [
            "Goal. Check how often an LLM judge agrees with human raters when grading open-ended answers. "
            "We compared a single judge prompt against three human raters on eight task families: math word "
            "problems, code review, summarization, translation, short stories, factual QA, safety refusals and "
            "multi-turn chat.",
            "Setup. 400 answers per task family, each rated by three people on a 1-5 scale. Agreement is the "
            "share of answers where the judge's score is within one point of the human median. We ran the judge "
            "twice with different answer orders to measure position bias.",
            "Result. The judge agreed with the human median on 5 of 8 task families. It disagreed most on short "
            "stories, multi-turn chat and safety refusals, where agreement fell below 60 percent. Swapping answer "
            "order changed the verdict on 11 percent of pairs.",
        ],
    ),
    (
        "What we changed",
        [
            "Adding a short rubric with two worked examples per task family raised agreement on the three weak "
            "families by 9 to 14 points. Asking the judge to cite the sentence that drove its score reduced "
            "position flips from 11 percent to 6 percent.",
            "Open questions. We do not yet know whether the rubric gains hold for a different judge model, and "
            "three raters per answer may be too few for the creative tasks. Next we will add two more raters to "
            "the short-story set and repeat the run with a second judge.",
        ],
    ),
]


def main():
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    for title, paragraphs in PAGES:
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.multi_cell(0, 8, title)
        pdf.ln(2)
        pdf.set_font("Helvetica", size=11)
        for para in paragraphs:
            pdf.multi_cell(0, 6, para)
            pdf.ln(4)
    out = Path(__file__).resolve().parents[3] / "data" / "sample" / "materials" / "sample_lab_notes.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out))
    print(out)


if __name__ == "__main__":
    main()
