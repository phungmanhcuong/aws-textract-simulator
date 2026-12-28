"""Which documents are scanned. All have one page and known content (benchmarks/docx_vs_pdf_textract/round<N>).
A document's value: 1 when it has form fields, which are then asked for too."""
ROUNDS = "benchmarks/docx_vs_pdf_textract"
SETS = {
    # used while the reading of scans was written
    "dev": {"round1/lab_report": 0, "round12/tax_invoice": 0, "round15/community_notice": 0, "round15/service_work_order": 1,
            "round4/packing_list": 0, "round12/policy_acknowledgement": 0, "round6/delivery_note": 0, "round8/meeting_agenda": 0},
    # chosen before the reader was finished and scored once with it (see README.md)
    "unseen": {"round7/order_confirmation": 0, "round9/donor_acknowledgement": 0, "round12/freight_quote": 0,
               "round8/catering_order": 0, "round15/quarterly_headcount": 0, "round15/hotel_booking_confirmation": 1,
               "round10/volunteer_signup": 0, "round11/inventory_count_sheet": 0},
}
SEED = {"dev": 1, "unseen": 77}


def scans(which: str, qualities) -> list:
    """(document, with form fields, quality): all of them for dev; for unseen every quality four times, each document in
    eight or nine of them."""
    docs = list(SETS[which].items())
    if which == "dev":
        return [(d, f, q) for d, f in docs for q in qualities]
    return [(d, f, q) for i, q in enumerate(qualities) for j, (d, f) in enumerate(docs) if (i + j) % 2 == 0]
