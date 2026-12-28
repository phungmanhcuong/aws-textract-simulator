"""Which documents are scanned. All have one page and known content (benchmarks/docx_vs_pdf_textract/round<N>)."""
ROUNDS = "benchmarks/docx_vs_pdf_textract"
SETS = {
    # used while the reading of scans was written
    "dev": {"round1/lab_report": 0, "round12/tax_invoice": 0, "round15/community_notice": 0, "round15/service_work_order": 1,
            "round4/packing_list": 0, "round12/policy_acknowledgement": 0, "round6/delivery_note": 0, "round8/meeting_agenda": 0},
}
SEED = {"dev": 1}
