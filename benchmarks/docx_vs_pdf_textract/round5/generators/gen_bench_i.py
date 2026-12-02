#!/usr/bin/env python3
"""Generate realistic benchmark PDFs and exact JSON ground truth using ReportLab.

Usage:
    python gen_bench_i.py OUTPUT_DIR
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import json
import os
import sys
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    HRFlowable,
    KeepTogether,
    ListFlowable,
    ListItem,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


@dataclass(frozen=True)
class CheckboxCell:
    """Marker representing a drawn checkbox inside a table cell."""

    checked: bool


class DrawnCheckbox(Flowable):
    """Vector-drawn square checkbox (tick mark when checked, no text)."""

    def __init__(self, checked: bool, size: float = 9.0):
        super().__init__()
        self.checked = checked
        self.width = size
        self.height = size

    def wrap(self, availWidth, availHeight):
        return self.width, self.height

    def draw(self):
        c = self.canv
        s = self.width
        c.saveState()
        c.setStrokeColor(colors.black)
        c.setFillColor(colors.white)
        c.setLineWidth(0.9)
        c.rect(0, 0, s, s, stroke=1, fill=1)
        if self.checked:
            c.setLineWidth(1.3)
            c.setLineCap(1)
            c.setLineJoin(1)
            path = c.beginPath()
            path.moveTo(s * 0.20, s * 0.50)
            path.lineTo(s * 0.43, s * 0.24)
            path.lineTo(s * 0.82, s * 0.78)
            c.drawPath(path, stroke=1, fill=0)
        c.restoreState()


class SignOffParagraph(Paragraph):
    """Paragraph that captures its drawn page coordinates for AcroForm placement."""

    def __init__(self, text, style, cb_name: str, cb_checked: bool, cb_tooltip: str):
        super().__init__(text, style)
        self.cb_name = cb_name
        self.cb_checked = cb_checked
        self.cb_tooltip = cb_tooltip
        self.drawn_x = None
        self.drawn_y = None

    def drawOn(self, canv, x, y, *args, **kwargs):
        self.drawn_x = x
        self.drawn_y = y
        super().drawOn(canv, x, y, *args, **kwargs)


class MaintenanceDocTemplate(BaseDocTemplate):
    """BaseDocTemplate that draws AcroForm checkboxes in afterFlowable."""

    def afterFlowable(self, flowable):
        if isinstance(flowable, SignOffParagraph) and flowable.drawn_x is not None:
            box_size = 10.5
            cb_x = flowable.drawn_x
            cb_y = flowable.drawn_y + (flowable.height - box_size) / 2.0
            self.canv.acroForm.checkbox(
                name=flowable.cb_name,
                tooltip=flowable.cb_tooltip,
                x=cb_x,
                y=cb_y,
                size=box_size,
                checked=flowable.cb_checked,
                buttonStyle="check",
                borderStyle="solid",
                borderWidth=1,
                borderColor=colors.black,
                fillColor=colors.white,
                textColor=colors.black,
                forceBorder=True,
            )


class NumberedCanvas(canvas.Canvas):
    """Deterministic canvas adding a 'Page N of M' footer on every page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int):
        self.saveState()
        self.setFont("Helvetica", 8.5)
        self.setFillColor(colors.HexColor("#444444"))
        page_w, _ = self._pagesize
        self.drawCentredString(
            page_w / 2.0,
            26,
            f"Page {self._pageNumber} of {page_count}",
        )
        self.restoreState()


def normalize_cell_text(text: str) -> str:
    """Join any line breaks with a single space."""
    return " ".join(text.splitlines()).strip()


def fmt_usd(amount: Decimal) -> str:
    """Format a Decimal dollar amount cleanly as $X,XXX.XX."""
    return f"${amount:,.2f}"


class DocumentAssembler:
    """Builds a ReportLab story and its matching truth dict from the same data."""

    def __init__(self, pdf_filename: str):
        self.story = []
        self.truth = {
            "document": pdf_filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

    def heading_flowable(self, text: str, level: int, style: ParagraphStyle) -> Paragraph:
        self.truth["headings"].append({"text": text, "level": level})
        return Paragraph(escape(text), style)

    def add_heading(self, text: str, level: int, style: ParagraphStyle) -> None:
        self.story.append(self.heading_flowable(text, level, style))

    def add_paragraph(self, text: str, style: ParagraphStyle) -> None:
        self.story.append(Paragraph(escape(text), style))

    def add_label_value_line(self, label: str, value: str, style: ParagraphStyle) -> None:
        markup = f"<b>{escape(label)}:</b> {escape(value)}"
        self.story.append(Paragraph(markup, style))

    def add_spacer(self, height: float) -> None:
        self.story.append(Spacer(1, height))

    def add_bullet_list(
        self,
        items: list,
        style: ParagraphStyle,
        bullet_font: str = "Helvetica",
        bullet_size: float = 9.5,
        bullet_char: str = "\u2022",
        sub_bullet_char: str = "\u2013",
    ) -> None:
        """Add a flat or two-level nested bulleted ListFlowable and record truth."""
        list_nodes = []
        for entry in items:
            if isinstance(entry, str):
                self.truth["list_items"].append({"text": entry, "label": None})
                list_nodes.append(ListItem(Paragraph(escape(entry), style)))
            else:
                parent_text = entry["text"]
                subitems = entry.get("subitems", [])
                self.truth["list_items"].append({"text": parent_text, "label": None})
                if subitems:
                    sub_nodes = []
                    for sub in subitems:
                        self.truth["list_items"].append({"text": sub, "label": None})
                        sub_nodes.append(ListItem(Paragraph(escape(sub), style)))
                    nested = ListFlowable(
                        sub_nodes,
                        bulletType="bullet",
                        start=sub_bullet_char,
                        bulletFontName=bullet_font,
                        bulletFontSize=bullet_size,
                        leftIndent=18,
                        bulletDedent=10,
                        spaceBefore=2,
                        spaceAfter=2,
                    )
                    list_nodes.append(
                        ListItem([Paragraph(escape(parent_text), style), nested])
                    )
                else:
                    list_nodes.append(ListItem(Paragraph(escape(parent_text), style)))

        self.story.append(
            ListFlowable(
                list_nodes,
                bulletType="bullet",
                start=bullet_char,
                bulletFontName=bullet_font,
                bulletFontSize=bullet_size,
                leftIndent=18,
                bulletDedent=10,
                spaceBefore=4,
                spaceAfter=6,
            )
        )

    def add_numbered_list(
        self,
        items: list,
        style: ParagraphStyle,
        bullet_font: str = "Helvetica",
        bullet_size: float = 9.5,
    ) -> None:
        """Add a numbered ListFlowable ('1.', '2.', ...) and record exact labels."""
        list_nodes = []
        for idx, text in enumerate(items, start=1):
            label = f"{idx}."
            self.truth["list_items"].append({"text": text, "label": label})
            list_nodes.append(ListItem(Paragraph(escape(text), style)))

        self.story.append(
            ListFlowable(
                list_nodes,
                bulletType="1",
                bulletFormat="%s.",
                bulletFontName=bullet_font,
                bulletFontSize=bullet_size,
                leftIndent=20,
                bulletDedent=14,
                spaceBefore=4,
                spaceAfter=6,
            )
        )

    def build_table(
        self,
        rows: list,
        col_widths: list,
        style_cmds: list,
        cell_style: ParagraphStyle,
        header_style: ParagraphStyle = None,
        header_rows: int = 1,
        merges: list = None,
        repeat_rows: int = 0,
        caption: str = None,
        caption_style: ParagraphStyle = None,
        cell_style_overrides: dict = None,
        col_alignments: dict = None,
    ) -> list:
        """Create caption + Table flowables and record exact table & checkbox truth."""
        merges = list(merges) if merges else []
        cell_style_overrides = cell_style_overrides or {}
        col_alignments = col_alignments or {}

        num_rows = len(rows)
        num_cols = len(rows[0]) if num_rows else 0

        covered_positions = set()
        span_cmds = []
        truth_merges = []
        for r0, c0, rs, cs in merges:
            assert rs >= 1 and cs >= 1 and (rs > 1 or cs > 1), "Invalid merge span"
            truth_merges.append([r0, c0, rs, cs])
            span_cmds.append(("SPAN", (c0, r0), (c0 + cs - 1, r0 + rs - 1)))
            for r in range(r0, r0 + rs):
                for c in range(c0, c0 + cs):
                    if (r, c) != (r0, c0):
                        covered_positions.add((r, c))

        aligned_style_cache = {}

        def style_for(r: int, c: int) -> ParagraphStyle:
            if (r, c) in cell_style_overrides:
                return cell_style_overrides[(r, c)]
            base = header_style if (header_style is not None and r < header_rows) else cell_style
            align = col_alignments.get(c)
            if align is None or base.alignment == align:
                return base
            key = (id(base), align)
            if key not in aligned_style_cache:
                aligned_style_cache[key] = ParagraphStyle(
                    name=f"{base.name}_a{align}",
                    parent=base,
                    alignment=align,
                )
            return aligned_style_cache[key]

        pdf_rows = []
        truth_cells = []
        for r in range(num_rows):
            pdf_row = []
            truth_row = []
            for c in range(num_cols):
                if (r, c) in covered_positions:
                    pdf_row.append("")
                    truth_row.append(None)
                    continue
                val = rows[r][c]
                if isinstance(val, CheckboxCell):
                    pdf_row.append(DrawnCheckbox(checked=val.checked))
                    truth_row.append("")
                    self.truth["checkboxes"].append(
                        {
                            "checked": val.checked,
                            "in_table": True,
                            "kind": "drawn",
                        }
                    )
                else:
                    raw = "" if val is None else str(val)
                    clean = normalize_cell_text(raw)
                    truth_row.append(clean)
                    if clean == "":
                        pdf_row.append("")
                    else:
                        pdf_row.append(Paragraph(escape(clean), style_for(r, c)))
            pdf_rows.append(pdf_row)
            truth_cells.append(truth_row)

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": truth_merges,
            }
        )

        flowables = []
        if caption is not None:
            assert caption_style is not None
            flowables.append(Paragraph(escape(caption), caption_style))

        table = Table(pdf_rows, colWidths=col_widths, repeatRows=repeat_rows)
        table.setStyle(TableStyle(list(style_cmds) + span_cmds))
        flowables.append(table)
        return flowables

    def add_table(self, **kwargs) -> None:
        self.story.extend(self.build_table(**kwargs))

    def build_signoff_line(
        self,
        text: str,
        checked: bool,
        field_name: str,
        style: ParagraphStyle,
    ) -> SignOffParagraph:
        """Create a SignOffParagraph whose AcroForm checkbox is placed in afterFlowable."""
        self.truth["checkboxes"].append(
            {
                "checked": checked,
                "in_table": False,
                "kind": "widget",
            }
        )
        return SignOffParagraph(
            escape(text),
            style,
            cb_name=field_name,
            cb_checked=checked,
            cb_tooltip=text,
        )

    def write_truth(self, truth_path: str) -> None:
        with open(truth_path, "w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def generate_loan_amortization(output_dir: str) -> None:
    """1. loan_amortization.pdf: portrait summary + landscape 36-row schedule."""
    name = "loan_amortization"
    pdf_path = os.path.join(output_dir, f"{name}.pdf")
    truth_path = os.path.join(output_dir, f"{name}.truth.json")

    principal = Decimal("72000.00")
    annual_rate = Decimal("0.06")
    monthly_rate = annual_rate / Decimal("12")
    term_months = 36

    factor = (Decimal("1") + monthly_rate) ** term_months
    monthly_payment = (
        principal * monthly_rate * factor / (factor - Decimal("1"))
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    schedule_rows = [
        ["Payment No.", "Date", "Payment", "Principal", "Interest", "Balance"]
    ]
    balance = principal
    total_payment = Decimal("0.00")
    total_principal = Decimal("0.00")
    total_interest = Decimal("0.00")
    final_payment = Decimal("0.00")

    start_year, start_month = 2025, 2
    for m in range(1, term_months + 1):
        abs_month = (start_year * 12 + (start_month - 1)) + (m - 1)
        yr, mo0 = divmod(abs_month, 12)
        due_date = f"{yr:04d}-{mo0 + 1:02d}-15"

        interest = (balance * monthly_rate).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if m < term_months:
            payment = monthly_payment
            principal_paid = payment - interest
            balance -= principal_paid
        else:
            principal_paid = balance
            payment = principal_paid + interest
            balance = Decimal("0.00")
            final_payment = payment

        total_payment += payment
        total_principal += principal_paid
        total_interest += interest

        schedule_rows.append(
            [
                str(m),
                due_date,
                fmt_usd(payment),
                fmt_usd(principal_paid),
                fmt_usd(interest),
                fmt_usd(balance),
            ]
        )

    assert total_principal == principal
    assert total_payment == principal + total_interest
    assert balance == Decimal("0.00")

    borrower_rows = [
        ["Borrower Name", "Northstar Logistics LLC", "Loan Account No.", "LN-2025-04819"],
        ["Primary Contact", "Hannah Morales", "Origination Date", "2025-01-15"],
        ["Principal Amount", fmt_usd(principal), "Annual Interest Rate", "6.00%"],
        ["Loan Term", f"{term_months} months", "First Payment Date", "2025-02-15"],
        ["Scheduled Payment", fmt_usd(monthly_payment), "Total Interest", fmt_usd(total_interest)],
        ["Payment Frequency", "Monthly", "Total of Payments", fmt_usd(total_payment)],
    ]

    title_style = ParagraphStyle(
        "LoanTitle",
        fontName="Helvetica-Bold",
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#1B365D"),
        spaceAfter=10,
    )
    h1_style = ParagraphStyle(
        "LoanH1",
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=colors.HexColor("#1B365D"),
        spaceBefore=8,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "LoanBody",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#222222"),
        spaceAfter=8,
    )
    note_style = ParagraphStyle(
        "LoanNote",
        fontName="Helvetica-Oblique",
        fontSize=9,
        leading=12.5,
        textColor=colors.HexColor("#333333"),
        spaceBefore=8,
        spaceAfter=4,
    )
    kv_label_style = ParagraphStyle(
        "KVLabel",
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#222222"),
    )
    kv_val_style = ParagraphStyle(
        "KVVal",
        fontName="Helvetica",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#222222"),
    )
    sched_header_style = ParagraphStyle(
        "SchedHdr",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.white,
    )
    sched_cell_style = ParagraphStyle(
        "SchedCell",
        fontName="Helvetica",
        fontSize=8.5,
        leading=10.5,
        textColor=colors.HexColor("#1A1A1A"),
    )

    asm = DocumentAssembler(f"{name}.pdf")
    asm.add_heading("Commercial Equipment Loan Amortization Schedule", 0, title_style)
    asm.add_paragraph(
        "This schedule summarizes the fixed-rate financing agreement issued to "
        "Northstar Logistics LLC for commercial delivery fleet expansion. Monthly "
        "installments are due on the fifteenth day of each month with no prepayment penalty.",
        body_style,
    )
    asm.add_heading("Borrower and Loan Details", 1, h1_style)

    kv_overrides = {}
    for r in range(len(borrower_rows)):
        kv_overrides[(r, 0)] = kv_label_style
        kv_overrides[(r, 2)] = kv_label_style

    asm.add_table(
        rows=borrower_rows,
        col_widths=[122, 136, 128, 130],
        style_cmds=[
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ],
        cell_style=kv_val_style,
        header_rows=0,
        cell_style_overrides=kv_overrides,
    )

    asm.add_spacer(10)
    asm.add_paragraph(
        "Interest is calculated monthly at one-twelfth of the stated annual rate "
        "on the unpaid principal balance. The full 36-month payment schedule begins "
        "on the following landscape page.",
        body_style,
    )

    asm.story.append(NextPageTemplate("landscape"))
    asm.story.append(PageBreak())

    asm.add_heading("Monthly Amortization Schedule", 1, h1_style)
    asm.add_paragraph(
        "All amounts are denominated in US dollars. Each installment reduces accrued "
        "monthly interest first and applies the remainder to principal.",
        body_style,
    )

    asm.add_table(
        rows=schedule_rows,
        col_widths=[86, 114, 124, 124, 124, 124],
        style_cmds=[
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#8899AA")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ],
        cell_style=sched_cell_style,
        header_style=sched_header_style,
        header_rows=1,
        repeat_rows=1,
        col_alignments={
            0: TA_CENTER,
            1: TA_CENTER,
            2: TA_RIGHT,
            3: TA_RIGHT,
            4: TA_RIGHT,
            5: TA_RIGHT,
        },
    )

    asm.add_paragraph(
        f"Note: Payment 36 is adjusted to {fmt_usd(final_payment)} to settle the "
        f"final rounding residual so that cumulative principal equals {fmt_usd(principal)}, "
        f"total interest equals {fmt_usd(total_interest)}, and total payments equal "
        f"{fmt_usd(total_payment)}.",
        note_style,
    )

    margin = 48
    p_w, p_h = letter
    l_w, l_h = landscape(letter)
    portrait_frame = Frame(
        margin, margin, p_w - 2 * margin, p_h - 2 * margin,
        id="portrait_frame", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )
    landscape_frame = Frame(
        margin, margin, l_w - 2 * margin, l_h - 2 * margin,
        id="landscape_frame", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )
    doc = BaseDocTemplate(
        pdf_path,
        pagesize=letter,
        pageTemplates=[
            PageTemplate(id="portrait", frames=[portrait_frame], pagesize=letter),
            PageTemplate(id="landscape", frames=[landscape_frame], pagesize=landscape(letter)),
        ],
        invariant=1,
    )
    doc.build(asm.story)
    asm.write_truth(truth_path)


def generate_lab_results(output_dir: str) -> None:
    """2. lab_results.pdf: clinic letterhead, patient lines, spanned sections, bullets."""
    name = "lab_results"
    pdf_path = os.path.join(output_dir, f"{name}.pdf")
    truth_path = os.path.join(output_dir, f"{name}.truth.json")

    clinic_lines = [
        "Harborview Clinical Diagnostics",
        "2400 Mercer Medical Plaza, Suite 310, Seattle, WA 98109",
        "Tel: (206) 555-0148 | CLIA ID: 50D0987654",
    ]
    patient_details = [
        ("Patient Name", "Arthur Pendelton"),
        ("Date of Birth", "1978-06-14"),
        ("Patient ID", "HV-884120"),
        ("Referring Physician", "Dr. Evelyn Sato, MD"),
        ("Specimen Collected", "2025-03-10 08:15"),
        ("Report Issued", "2025-03-11 14:30"),
        ("Accession Number", "ACC-2025-031094"),
    ]

    results_rows = [
        ["Test", "Result", "Units", "Reference range", "Flag"],
        ["Haematology", None, None, None, None],
        ["Haemoglobin", "146", "g/L", "135 - 175", ""],
        ["White Blood Cell Count", "6.8", "x10^9/L", "4.0 - 11.0", ""],
        ["Platelets", "242", "x10^9/L", "150 - 400", ""],
        ["Red Blood Cell Count", "4.95", "x10^12/L", "4.50 - 5.90", ""],
        ["Haematocrit", "0.43", "L/L", "0.40 - 0.50", ""],
        ["Mean Corpuscular Volume", "87", "fL", "80 - 96", ""],
        ["Neutrophils", "3.9", "x10^9/L", "1.8 - 7.5", ""],
        ["Biochemistry", None, None, None, None],
        ["Fasting Glucose", "6.4", "mmol/L", "3.9 - 5.5", "H"],
        ["HbA1c", "41", "mmol/mol", "20 - 42", ""],
        ["Creatinine", "84", "umol/L", "62 - 106", ""],
        ["eGFR (CKD-EPI)", "89", "mL/min/1.73m2", "> 60", ""],
        ["Sodium", "140", "mmol/L", "136 - 145", ""],
        ["Potassium", "4.3", "mmol/L", "3.5 - 5.1", ""],
        ["ALT", "28", "U/L", "10 - 45", ""],
        ["AST", "24", "U/L", "10 - 40", ""],
        ["Total Cholesterol", "5.8", "mmol/L", "0.0 - 5.2", "H"],
        ["HDL Cholesterol", "1.35", "mmol/L", "> 1.00", ""],
    ]
    section_row_indices = [1, 9]
    merges = [(r, 0, 1, 5) for r in section_row_indices]

    comments = [
        "Fasting glucose is mildly elevated above the standard reference interval; confirm fasting status and repeat in 3 months.",
        "Total cholesterol exceeds the target upper limit of 5.2 mmol/L; consider full fasting lipid profiling and dietary review.",
        "Complete haematology panel indices fall within expected adult male reference intervals with no abnormal morphology observed.",
        "All specimens arrived intact within required temperature bounds and passed automated haemolysis and lipaemia checks.",
    ]

    clinic_name_style = ParagraphStyle(
        "ClinicName",
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        textColor=colors.HexColor("#124E5B"),
        spaceAfter=1,
    )
    clinic_sub_style = ParagraphStyle(
        "ClinicSub",
        fontName="Helvetica",
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor("#444444"),
        spaceAfter=1,
    )
    title_style = ParagraphStyle(
        "LabTitle",
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=19,
        textColor=colors.HexColor("#111111"),
        spaceBefore=8,
        spaceAfter=8,
    )
    h1_style = ParagraphStyle(
        "LabH1",
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#124E5B"),
        spaceBefore=10,
        spaceAfter=5,
    )
    detail_style = ParagraphStyle(
        "PatientDetail",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1A1A1A"),
        spaceAfter=1.5,
    )
    body_style = ParagraphStyle(
        "LabBody",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1A1A1A"),
    )
    sig_style = ParagraphStyle(
        "LabSig",
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#1A1A1A"),
        spaceBefore=14,
    )
    hdr_style = ParagraphStyle(
        "LabTblHdr",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.white,
    )
    sec_style = ParagraphStyle(
        "LabSecRow",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.HexColor("#124E5B"),
    )
    cell_style = ParagraphStyle(
        "LabCell",
        fontName="Helvetica",
        fontSize=8.5,
        leading=10.5,
        textColor=colors.HexColor("#1A1A1A"),
    )
    flag_style = ParagraphStyle(
        "LabFlag",
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=10.5,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#A61C1C"),
    )

    asm = DocumentAssembler(f"{name}.pdf")
    asm.add_paragraph(clinic_lines[0], clinic_name_style)
    asm.add_paragraph(clinic_lines[1], clinic_sub_style)
    asm.add_paragraph(clinic_lines[2], clinic_sub_style)
    asm.add_spacer(4)
    asm.story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#124E5B")))

    asm.add_heading("Laboratory Diagnostic Report", 0, title_style)

    for label, value in patient_details:
        asm.add_label_value_line(label, value, detail_style)

    asm.add_heading("Analytical Results", 1, h1_style)

    overrides = {}
    extra_cmds = []
    for r in section_row_indices:
        overrides[(r, 0)] = sec_style
        extra_cmds.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#E6F0F2")))
    for r in range(1, len(results_rows)):
        if r not in section_row_indices and results_rows[r][4]:
            overrides[(r, 4)] = flag_style

    asm.add_table(
        rows=results_rows,
        col_widths=[175, 65, 90, 120, 49],
        style_cmds=[
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#124E5B")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#88999E")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ] + extra_cmds,
        cell_style=cell_style,
        header_style=hdr_style,
        header_rows=1,
        merges=merges,
        repeat_rows=1,
        cell_style_overrides=overrides,
        col_alignments={1: TA_RIGHT, 2: TA_LEFT, 3: TA_CENTER, 4: TA_CENTER},
    )

    asm.add_heading("Clinical Comments", 1, h1_style)
    asm.add_bullet_list(comments, body_style, bullet_font="Helvetica", bullet_size=9.5)
    asm.add_paragraph("Reviewed by: ____________", sig_style)

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=48,
        rightMargin=48,
        topMargin=42,
        bottomMargin=42,
        invariant=1,
    )
    doc.build(asm.story)
    asm.write_truth(truth_path)


def generate_insurance_claim(output_dir: str) -> None:
    """3. insurance_claim.pdf: checkboxes, row-span table, numbered list, Page N of M."""
    name = "insurance_claim"
    pdf_path = os.path.join(output_dir, f"{name}.pdf")
    truth_path = os.path.join(output_dir, f"{name}.truth.json")

    damage_entries = [
        (
            "Commercial Deck Oven",
            [
                ("Main heating element and control board damaged by water surge", "2022-08-19", Decimal("3450.00")),
                ("Refractory baking stone deck replacement and temperature calibration", "2022-08-19", Decimal("1200.00")),
            ],
        ),
        (
            "Walk-In Cooler Compressor",
            [
                ("Condenser unit shorted during municipal utility outage", "2023-03-11", Decimal("2650.00")),
            ],
        ),
        (
            "POS Terminal Bundle",
            [
                ("Front-counter touchscreen terminal and thermal receipt printer", "2024-01-22", Decimal("1450.00")),
                ("Rear kitchen display monitor and managed Ethernet switch", "2024-01-22", Decimal("850.00")),
            ],
        ),
        (
            "Dry-Goods Shelving and Stock",
            [
                ("Water-damaged stainless steel racks and sealed flour inventory", "2024-11-05", Decimal("2250.00")),
            ],
        ),
    ]

    damage_rows = [["Item", "Description", "Purchase date", "Estimated cost"]]
    damage_merges = []
    total_claimed = Decimal("0.00")

    for item_name, sub_rows in damage_entries:
        start_row = len(damage_rows)
        for idx, (desc, p_date, cost) in enumerate(sub_rows):
            total_claimed += cost
            damage_rows.append(
                [item_name if idx == 0 else None, desc, p_date, fmt_usd(cost)]
            )
        if len(sub_rows) > 1:
            damage_merges.append((start_row, 0, len(sub_rows), 1))

    total_row_idx = len(damage_rows)
    damage_rows.append(["Total Estimated Cost", "", "", fmt_usd(total_claimed)])

    claim_details = [
        ["Claim Number", "CLM-2025-09142"],
        ["Policy Number", "CP-774018-B"],
        ["Policyholder", "Crestline Bakery & Cafe Inc."],
        ["Date of Loss", "2025-04-03"],
        ["Date Reported", "2025-04-04"],
        ["Loss Location", "418 Alder Street, Portland, OR 97204"],
        ["Assigned Adjuster", "Marcus Vance"],
        ["Total Claimed Amount", fmt_usd(total_claimed)],
    ]

    incident_questions = [
        ("Was the municipal fire department or utility emergency crew dispatched to the premises?", True),
        ("Did any employee or customer sustain a bodily injury during the incident?", False),
        ("Were temporary mitigation repairs completed to prevent secondary water damage?", True),
        ("Has the property experienced a similar water or electrical loss in the past five years?", False),
        ("Are photographs of the damaged equipment available prior to disposal or repair?", True),
        ("Is any third-party contractor or landlord potentially responsible for the pipe failure?", True),
    ]
    checklist_rows = [["Question", "Yes", "No"]]
    for question, is_yes in incident_questions:
        checklist_rows.append(
            [question, CheckboxCell(checked=is_yes), CheckboxCell(checked=not is_yes)]
        )

    required_docs = [
        "Signed commercial property proof-of-loss statement certified by an authorized corporate officer and dated within thirty days of the incident.",
        "Original purchase invoices, capital asset ledger entries, or manufacturer serial number records verifying ownership for every listed equipment item.",
        "Itemized repair quotes or replacement estimates from licensed commercial kitchen technicians showing labor hours and replacement part numbers.",
        "Timestamped color photographs documenting overall room conditions, water line intrusion points, and close-up views of each damaged appliance.",
        "Municipal utility incident report or licensed plumber diagnostic invoice describing the root cause of the supply line failure and mitigation steps.",
    ]

    title_style = ParagraphStyle(
        "ClaimTitle",
        fontName="Helvetica-Bold",
        fontSize=15.5,
        leading=19,
        textColor=colors.HexColor("#1F3A5F"),
        spaceAfter=8,
    )
    h1_style = ParagraphStyle(
        "ClaimH1",
        fontName="Helvetica-Bold",
        fontSize=11.5,
        leading=14.5,
        textColor=colors.HexColor("#1F3A5F"),
        spaceBefore=10,
        spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "ClaimBody",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#222222"),
        spaceAfter=5,
    )
    list_style = ParagraphStyle(
        "ClaimList",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#222222"),
        spaceAfter=5,
    )
    hdr_style = ParagraphStyle(
        "ClaimHdr",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11,
        textColor=colors.white,
    )
    label_cell_style = ParagraphStyle(
        "ClaimLblCell",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11.5,
        textColor=colors.HexColor("#222222"),
    )
    cell_style = ParagraphStyle(
        "ClaimCell",
        fontName="Helvetica",
        fontSize=9,
        leading=11.5,
        textColor=colors.HexColor("#222222"),
    )
    total_style = ParagraphStyle(
        "ClaimTotal",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11.5,
        textColor=colors.HexColor("#1F3A5F"),
    )
    total_right_style = ParagraphStyle(
        "ClaimTotalRight",
        parent=total_style,
        alignment=TA_RIGHT,
    )

    asm = DocumentAssembler(f"{name}.pdf")
    asm.add_heading("Commercial Property Insurance Claim Form", 0, title_style)
    asm.add_paragraph(
        "Complete all sections below and submit this claim package with supporting "
        "documentation to Pacific Mutual Commercial Claims within 30 calendar days.",
        body_style,
    )

    asm.add_heading("Claim Details", 1, h1_style)
    detail_overrides = {(r, 0): label_cell_style for r in range(len(claim_details))}
    asm.add_table(
        rows=claim_details,
        col_widths=[172, 340],
        style_cmds=[
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF2F7")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#8A99AD")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ],
        cell_style=cell_style,
        header_rows=0,
        cell_style_overrides=detail_overrides,
    )

    asm.add_heading("Incident Checklist", 1, h1_style)
    asm.add_table(
        rows=checklist_rows,
        col_widths=[412, 50, 50],
        style_cmds=[
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#8A99AD")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 1), (2, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ],
        cell_style=cell_style,
        header_style=hdr_style,
        header_rows=1,
        col_alignments={1: TA_CENTER, 2: TA_CENTER},
    )

    damage_heading = asm.heading_flowable("Itemized Damage Schedule", 1, h1_style)
    damage_flowables = asm.build_table(
        rows=damage_rows,
        col_widths=[122, 224, 80, 86],
        style_cmds=[
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
            ("BACKGROUND", (0, total_row_idx), (-1, total_row_idx), colors.HexColor("#EEF2F7")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#8A99AD")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ],
        cell_style=cell_style,
        header_style=hdr_style,
        header_rows=1,
        merges=damage_merges,
        repeat_rows=1,
        cell_style_overrides={
            (total_row_idx, 0): total_style,
            (total_row_idx, 3): total_right_style,
        },
        col_alignments={2: TA_CENTER, 3: TA_RIGHT},
    )
    asm.story.append(KeepTogether([damage_heading] + damage_flowables))

    asm.add_heading("Required Supporting Documents", 1, h1_style)
    asm.add_paragraph(
        "Attach copies of the following five records in the order listed so the "
        "claims adjuster can verify coverage and issue settlement without delay:",
        body_style,
    )
    asm.add_numbered_list(required_docs, list_style, bullet_font="Helvetica", bullet_size=9.5)

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        leftMargin=50,
        rightMargin=50,
        topMargin=48,
        bottomMargin=52,
        invariant=1,
    )
    doc.build(asm.story, canvasmaker=NumberedCanvas)
    asm.write_truth(truth_path)


def generate_course_syllabus(output_dir: str) -> None:
    """4. course_syllabus.pdf: Times-Roman, H1/H2, horizontal-line & striped tables, nested list."""
    name = "course_syllabus"
    pdf_path = os.path.join(output_dir, f"{name}.pdf")
    truth_path = os.path.join(output_dir, f"{name}.truth.json")

    objectives = [
        {
            "text": "Formulate structured business questions and translate operational metrics into analytical models.",
            "subitems": [
                "Distinguish descriptive reporting from causal and predictive modeling tasks.",
                "Identify relevant key performance indicators and measurable decision constraints.",
            ],
        },
        {
            "text": "Prepare, audit, and transform relational and spreadsheet datasets for reproducible analysis.",
            "subitems": [
                "Detect missingness patterns, duplicate keys, and unit inconsistencies.",
                "Document repeatable cleaning pipelines and data validation checks.",
            ],
        },
        {
            "text": "Evaluate regression, forecasting, and optimization models using out-of-sample validation.",
            "subitems": [],
        },
        {
            "text": "Communicate quantitative findings clearly to executive and non-technical stakeholders.",
            "subitems": [
                "Design concise summary tables and executive memos with explicit uncertainty bounds.",
                "Defend modeling assumptions and trade-offs during peer review sessions.",
            ],
        },
    ]

    schedule_rows = [
        ["Week", "Topic", "Reading", "Due"],
        ["1", "Decision Framing and Data Architecture", "Ch. 1, pp. 1-24", "Diagnostic Survey"],
        ["2", "Exploratory Analysis and Summary Metrics", "Ch. 2, pp. 25-58", "Lab 1"],
        ["3", "Probability Models and Sampling Variation", "Ch. 3, pp. 59-92", "Lab 2"],
        ["4", "Hypothesis Testing and A/B Experimentation", "Ch. 4, pp. 93-128", "Lab 3"],
        ["5", "Linear Regression and Elasticity Estimation", "Ch. 5, pp. 129-166", "Case Study Brief 1"],
        ["6", "Model Diagnostics and Feature Engineering", "Ch. 6, pp. 167-198", "Lab 4"],
        ["7", "Midterm Review and In-Class Examination", "Review Notes", "Midterm Exam"],
        ["8", "Classification and Customer Churn Scoring", "Ch. 7, pp. 199-236", "Lab 5"],
        ["9", "Time-Series Decomposition and Demand Forecasting", "Ch. 8, pp. 237-272", "Lab 6"],
        ["10", "Linear Optimization and Resource Allocation", "Ch. 9, pp. 273-308", "Case Study Brief 2"],
        ["11", "Simulation and Risk Sensitivity Analysis", "Ch. 10, pp. 309-340", "Capstone Draft"],
        ["12", "Executive Presentations and Course Synthesis", "Selected Cases", "Capstone Final Report"],
    ]

    grading_components = [
        ("Weekly Lab Exercises (6 labs)", 20),
        ("Case Study Briefs (2 briefs)", 20),
        ("Midterm Examination", 25),
        ("Capstone Analytics Project", 25),
        ("Class Participation and Peer Review", 10),
    ]
    total_weight = sum(w for _, w in grading_components)
    assert total_weight == 100

    grading_rows = [["Component", "Weight"]]
    for comp, wt in grading_components:
        grading_rows.append([comp, f"{wt}%"])
    grading_rows.append(["Total", f"{total_weight}%"])

    title_style = ParagraphStyle(
        "SylTitle",
        fontName="Times-Bold",
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#1A1A1A"),
        spaceAfter=6,
    )
    meta_style = ParagraphStyle(
        "SylMeta",
        fontName="Times-Roman",
        fontSize=10,
        leading=13.5,
        textColor=colors.HexColor("#333333"),
        spaceAfter=2,
    )
    h1_style = ParagraphStyle(
        "SylH1",
        fontName="Times-Bold",
        fontSize=13,
        leading=16,
        textColor=colors.HexColor("#1B365D"),
        spaceBefore=12,
        spaceAfter=5,
    )
    h2_style = ParagraphStyle(
        "SylH2",
        fontName="Times-Bold",
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#2C4A70"),
        spaceBefore=9,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "SylBody",
        fontName="Times-Roman",
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#1A1A1A"),
        spaceAfter=6,
    )
    caption_style = ParagraphStyle(
        "SylCaption",
        fontName="Times-Bold",
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#222222"),
        spaceBefore=6,
        spaceAfter=4,
    )
    tbl_hdr_style = ParagraphStyle(
        "SylTblHdr",
        fontName="Times-Bold",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#1A1A1A"),
    )
    tbl_hdr_white_style = ParagraphStyle(
        "SylTblHdrW",
        fontName="Times-Bold",
        fontSize=9.5,
        leading=12,
        textColor=colors.white,
    )
    tbl_cell_style = ParagraphStyle(
        "SylTblCell",
        fontName="Times-Roman",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#1A1A1A"),
    )
    tbl_total_style = ParagraphStyle(
        "SylTblTotal",
        fontName="Times-Bold",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#1A1A1A"),
    )
    tbl_total_right_style = ParagraphStyle(
        "SylTblTotalR",
        parent=tbl_total_style,
        alignment=TA_RIGHT,
    )

    asm = DocumentAssembler(f"{name}.pdf")
    asm.add_heading("DATA 310: Applied Business Analytics — Course Syllabus", 0, title_style)
    asm.add_paragraph("Term: Autumn 2025 | Credits: 4.0 | Department of Decision Sciences", meta_style)
    asm.add_paragraph("Instructor: Prof. Claire Whitaker (c.whitaker@northbridge.edu)", meta_style)
    asm.add_paragraph("Schedule: Tuesdays and Thursdays, 10:30 - 11:50, Hall 204 | Office Hours: Wednesdays 14:00 - 16:00", meta_style)
    asm.add_spacer(4)
    asm.story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#1B365D")))

    asm.add_heading("Course Overview", 1, h1_style)
    asm.add_paragraph(
        "Applied Business Analytics introduces quantitative methods used by operations, "
        "finance, and product teams to make evidence-based decisions under uncertainty. "
        "Lectures pair statistical foundations with hands-on empirical case studies drawn "
        "from retail inventory, subscription retention, and service capacity planning.",
        body_style,
    )
    asm.add_paragraph(
        "Students work with realistic multi-table business records throughout the term, "
        "progressing from exploratory audit checks to predictive modeling and constrained "
        "optimization. Emphasis is placed on transparent assumptions and clear managerial writing.",
        body_style,
    )

    asm.add_heading("Learning Objectives", 2, h2_style)
    asm.add_paragraph(
        "Upon completing this course, students will be able to demonstrate the following competencies:",
        body_style,
    )
    asm.add_bullet_list(
        objectives,
        body_style,
        bullet_font="Times-Roman",
        bullet_size=10,
        bullet_char="\u2022",
        sub_bullet_char="\u2013",
    )

    asm.add_heading("Prerequisites and Required Materials", 2, h2_style)
    asm.add_paragraph(
        "Students must have completed Introductory Statistics (STAT 201) and Principles "
        "of Microeconomics (ECON 102) with a grade of C or higher. The required textbook is "
        "Quantitative Methods for Enterprise Decisions (4th ed., Bennett & Rao). All lab "
        "datasets and code notebooks are distributed through the course portal.",
        body_style,
    )

    asm.add_heading("Weekly Course Schedule", 1, h1_style)
    asm.add_paragraph(
        "Readings should be completed prior to Tuesday lectures. Lab exercises are due "
        "Fridays at 17:00 unless noted otherwise.",
        body_style,
    )

    sched_cmds = [
        ("LINEABOVE", (0, 0), (-1, 0), 1.2, colors.HexColor("#1B365D")),
        ("LINEBELOW", (0, 0), (-1, 0), 0.9, colors.HexColor("#1B365D")),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, colors.HexColor("#BBBBBB")),
        ("LINEBELOW", (0, -1), (-1, -1), 1.2, colors.HexColor("#1B365D")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    asm.add_table(
        rows=schedule_rows,
        col_widths=[42, 215, 118, 120],
        style_cmds=sched_cmds,
        cell_style=tbl_cell_style,
        header_style=tbl_hdr_style,
        header_rows=1,
        repeat_rows=1,
        caption="Table 1: Weekly Course Schedule",
        caption_style=caption_style,
        col_alignments={0: TA_CENTER},
    )

    asm.add_heading("Assessment and Grading", 1, h1_style)
    asm.add_paragraph(
        "Final course grades are weighted across individual assessments, applied case "
        "briefs, and the team capstone project according to the breakdown below.",
        body_style,
    )

    total_grade_idx = len(grading_rows) - 1
    grading_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2C4A70")),
        (
            "ROWBACKGROUNDS",
            (0, 1),
            (-1, -1),
            [colors.HexColor("#F2F5F9"), colors.white],
        ),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]
    asm.add_table(
        rows=grading_rows,
        col_widths=[365, 130],
        style_cmds=grading_cmds,
        cell_style=tbl_cell_style,
        header_style=tbl_hdr_white_style,
        header_rows=1,
        caption="Table 2: Course Grading Breakdown",
        caption_style=caption_style,
        cell_style_overrides={
            (total_grade_idx, 0): tbl_total_style,
            (total_grade_idx, 1): tbl_total_right_style,
        },
        col_alignments={1: TA_RIGHT},
    )

    asm.add_heading("Late Submission and Academic Integrity Policy", 2, h2_style)
    asm.add_paragraph(
        "Each student receives one 48-hour grace extension usable on any weekly lab "
        "exercise without penalty. Subsequent late submissions incur a 10 percent deduction "
        "per calendar day and are not accepted once solutions are published.",
        body_style,
    )
    asm.add_paragraph(
        "All submitted code, tables, and written briefs must reflect original work. "
        "Students may discuss conceptual approaches with classmates, but sharing scripts, "
        "spreadsheets, or prose across individuals or teams violates the university honor code.",
        body_style,
    )

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=50,
        rightMargin=50,
        topMargin=46,
        bottomMargin=46,
        invariant=1,
    )
    doc.build(asm.story)
    asm.write_truth(truth_path)


def generate_maintenance_log(output_dir: str) -> None:
    """5. maintenance_log.pdf: borderless details, 30-row log, spanned summary, AcroForm sign-offs."""
    name = "maintenance_log"
    pdf_path = os.path.join(output_dir, f"{name}.pdf")
    truth_path = os.path.join(output_dir, f"{name}.truth.json")

    equipment_rows = [
        ["Asset ID", "CNC-M402"],
        ["Equipment Model", "Haas VF-4SS Vertical Machining Center"],
        ["Serial Number", "SN-1198472"],
        ["Facility Location", "Building B, Machining Bay 3"],
        ["Log Period", "2025-01-01 to 2025-06-30"],
        ["Maintenance Supervisor", "David Kowalski"],
    ]

    # 30 tasks: 21 Done (70.0%), 6 Pending (20.0%), 3 Deferred (10.0%)
    log_entries = [
        ("2025-01-06", "Inspect spindle taper and clean drawbar assembly", "R. Patel", Decimal("1.5"), "Done"),
        ("2025-01-10", "Check way lube reservoir and flush distribution lines", "M. Chen", Decimal("1.0"), "Done"),
        ("2025-01-15", "Replace primary coolant filter cartridge", "S. Alvarez", Decimal("0.5"), "Done"),
        ("2025-01-22", "Verify X and Y axis backlash with dial indicator", "R. Patel", Decimal("2.0"), "Done"),
        ("2025-01-29", "Clean chip auger chute and inspect drive chain tension", "T. Okafor", Decimal("1.5"), "Done"),
        ("2025-02-04", "Test emergency stop circuit and enclosure door interlocks", "M. Chen", Decimal("1.0"), "Done"),
        ("2025-02-11", "Inspect air pressure regulator and drain moisture trap", "S. Alvarez", Decimal("0.5"), "Done"),
        ("2025-02-18", "Calibrate automatic tool changer arm alignment", "R. Patel", Decimal("2.5"), "Done"),
        ("2025-02-25", "Check spindle chiller glycol concentration and flow rate", "T. Okafor", Decimal("1.0"), "Done"),
        ("2025-03-03", "Vacuum electrical cabinet intake screens and replace mats", "M. Chen", Decimal("1.0"), "Done"),
        ("2025-03-10", "Inspect Z-axis ballscrew wiper seals for wear", "R. Patel", Decimal("1.5"), "Done"),
        ("2025-03-17", "Skim tramp oil from coolant sump and verify concentration", "S. Alvarez", Decimal("1.0"), "Done"),
        ("2025-03-24", "Measure spindle bearing vibration at 10,000 RPM", "R. Patel", Decimal("2.0"), "Done"),
        ("2025-03-31", "Replace worn tool carousel pocket retention clips", "T. Okafor", Decimal("1.5"), "Done"),
        ("2025-04-07", "Torque check vise mounting bolts and table T-slots", "M. Chen", Decimal("1.0"), "Done"),
        ("2025-04-14", "Inspect hydraulic counterbalance pressure gauge", "S. Alvarez", Decimal("1.0"), "Done"),
        ("2025-04-21", "Flush through-spindle coolant high-pressure manifold", "R. Patel", Decimal("2.0"), "Done"),
        ("2025-04-28", "Clean optical encoder scales and verify homing repeatability", "M. Chen", Decimal("2.5"), "Done"),
        ("2025-05-05", "Lubricate side-mount tool changer cam follower bearings", "T. Okafor", Decimal("1.5"), "Done"),
        ("2025-05-12", "Inspect flexible cable carrier hoses for abrasion", "S. Alvarez", Decimal("1.0"), "Done"),
        ("2025-05-19", "Test spindle orientation repeatability for rigid tapping", "R. Patel", Decimal("1.5"), "Done"),
        ("2025-05-26", "Replace coolant tank level float switch assembly", "T. Okafor", Decimal("1.5"), "Pending"),
        ("2025-06-02", "Perform semi-annual geometric squareness verification", "R. Patel", Decimal("3.0"), "Pending"),
        ("2025-06-06", "Rebuild secondary washdown coolant pump seal kit", "S. Alvarez", Decimal("2.0"), "Deferred"),
        ("2025-06-10", "Inspect servo amplifier cooling fans and terminal lugs", "M. Chen", Decimal("1.5"), "Pending"),
        ("2025-06-14", "Replace enclosure window polycarbonate safety panel", "T. Okafor", Decimal("2.0"), "Deferred"),
        ("2025-06-18", "Backup CNC controller parameters and tool offset tables", "M. Chen", Decimal("0.5"), "Pending"),
        ("2025-06-21", "Inspect pneumatic drawbar piston stroke and air leak rate", "R. Patel", Decimal("1.5"), "Pending"),
        ("2025-06-25", "Overhaul rotary fourth-axis brake clamp assembly", "R. Patel", Decimal("3.5"), "Deferred"),
        ("2025-06-28", "Replace mist collector HEPA final filter element", "S. Alvarez", Decimal("1.0"), "Pending"),
    ]
    assert len(log_entries) == 30

    log_rows = [["Date", "Task", "Technician", "Hours", "Status"]]
    status_order = ["Done", "Pending", "Deferred"]
    status_counts = {s: 0 for s in status_order}
    status_hours = {s: Decimal("0.0") for s in status_order}

    for dt, task, tech, hrs, status in log_entries:
        assert status in status_counts
        status_counts[status] += 1
        status_hours[status] += hrs
        log_rows.append([dt, task, tech, f"{hrs:.1f}", status])

    total_tasks = sum(status_counts.values())
    total_hours = sum(status_hours.values(), Decimal("0.0"))
    assert total_tasks == 30

    summary_rows = [["Status", "Task Count", "Share of Tasks", "Hours"]]
    for status in status_order:
        cnt = status_counts[status]
        pct = (Decimal(cnt) * Decimal("100") / Decimal(total_tasks)).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        summary_rows.append([status, str(cnt), f"{pct:.1f}%", f"{status_hours[status]:.1f}"])

    total_summary_row_idx = len(summary_rows)
    summary_rows.append(["Total hours", None, None, f"{total_hours:.1f}"])
    summary_merges = [(total_summary_row_idx, 0, 1, 3)]

    signoffs = [
        (
            "signoff_lead",
            True,
            "Sign-off — Maintenance Lead: Verified completed work orders and parts usage.",
        ),
        (
            "signoff_ehs",
            True,
            "Sign-off — Safety Officer: Confirmed lockout/tagout clearance and interlocks.",
        ),
        (
            "signoff_plant",
            False,
            "Sign-off — Plant Manager: Approved semi-annual preventive maintenance audit.",
        ),
    ]

    title_style = ParagraphStyle(
        "MaintTitle",
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=18.5,
        textColor=colors.HexColor("#1E3A3A"),
        spaceAfter=6,
    )
    h1_style = ParagraphStyle(
        "MaintH1",
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#1E3A3A"),
        spaceBefore=8,
        spaceAfter=4,
    )
    kv_lbl_style = ParagraphStyle(
        "MaintKVLbl",
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=11.5,
        textColor=colors.HexColor("#222222"),
    )
    kv_val_style = ParagraphStyle(
        "MaintKVVal",
        fontName="Helvetica",
        fontSize=9,
        leading=11.5,
        textColor=colors.HexColor("#222222"),
    )
    hdr_style = ParagraphStyle(
        "MaintHdr",
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=10.5,
        textColor=colors.white,
    )
    cell_style = ParagraphStyle(
        "MaintCell",
        fontName="Helvetica",
        fontSize=8.2,
        leading=10,
        textColor=colors.HexColor("#1A1A1A"),
    )
    total_style = ParagraphStyle(
        "MaintTotal",
        fontName="Helvetica-Bold",
        fontSize=8.8,
        leading=11,
        textColor=colors.HexColor("#1E3A3A"),
    )
    total_right_style = ParagraphStyle(
        "MaintTotalRight",
        parent=total_style,
        alignment=TA_RIGHT,
    )
    signoff_style = ParagraphStyle(
        "SignOffLine",
        fontName="Helvetica",
        fontSize=9.2,
        leading=14,
        leftIndent=18,
        textColor=colors.HexColor("#1A1A1A"),
        spaceBefore=4,
        spaceAfter=4,
    )

    asm = DocumentAssembler(f"{name}.pdf")
    asm.add_heading("Preventive Maintenance Log — CNC Milling Center", 0, title_style)

    asm.add_heading("Equipment Details", 1, h1_style)
    eq_overrides = {(r, 0): kv_lbl_style for r in range(len(equipment_rows))}
    asm.add_table(
        rows=equipment_rows,
        col_widths=[145, 366],
        style_cmds=[
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ],
        cell_style=kv_val_style,
        header_rows=0,
        cell_style_overrides=eq_overrides,
    )

    asm.add_heading("Maintenance Activity Log", 1, h1_style)
    asm.add_table(
        rows=log_rows,
        col_widths=[64, 275, 68, 46, 58],
        style_cmds=[
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A3A")),
            ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#8A9B9B")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ],
        cell_style=cell_style,
        header_style=hdr_style,
        header_rows=1,
        repeat_rows=1,
        col_alignments={0: TA_CENTER, 3: TA_RIGHT, 4: TA_CENTER},
    )

    asm.add_heading("Hours Summary", 1, h1_style)
    asm.add_table(
        rows=summary_rows,
        col_widths=[160, 115, 126, 110],
        style_cmds=[
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A3A")),
            ("BACKGROUND", (0, total_summary_row_idx), (-1, total_summary_row_idx), colors.HexColor("#E8F0F0")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#8A9B9B")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ],
        cell_style=cell_style,
        header_style=hdr_style,
        header_rows=1,
        merges=summary_merges,
        cell_style_overrides={
            (total_summary_row_idx, 0): total_style,
            (total_summary_row_idx, 3): total_right_style,
        },
        col_alignments={1: TA_RIGHT, 2: TA_RIGHT, 3: TA_RIGHT},
    )

    signoff_heading = asm.heading_flowable("Supervisor Sign-off", 1, h1_style)
    signoff_flowables = [
        asm.build_signoff_line(line_text, checked, field_name, signoff_style)
        for field_name, checked, line_text in signoffs
    ]
    asm.story.append(KeepTogether([signoff_heading] + signoff_flowables))

    margin_x = 42
    margin_y = 40
    a4_w, a4_h = A4
    main_frame = Frame(
        margin_x,
        margin_y,
        a4_w - 2 * margin_x,
        a4_h - 2 * margin_y,
        id="main_frame",
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    doc = MaintenanceDocTemplate(
        pdf_path,
        pagesize=A4,
        pageTemplates=[PageTemplate(id="main", frames=[main_frame], pagesize=A4)],
        invariant=1,
    )
    doc.build(asm.story)
    asm.write_truth(truth_path)


def main(argv: list) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_i.py OUTPUT_DIR\n")
        return 2

    output_dir = argv[1]
    os.makedirs(output_dir, exist_ok=True)

    generate_loan_amortization(output_dir)
    generate_lab_results(output_dir)
    generate_insurance_claim(output_dir)
    generate_course_syllabus(output_dir)
    generate_maintenance_log(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
