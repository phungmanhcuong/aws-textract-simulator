from pathlib import Path

from textract_simulator import analyze_document

response = analyze_document(Path(__file__).parent / "invoice.docx")  # LAYOUT + TABLES, like GetDocumentAnalysis

blocks = response["Blocks"]
lines = [b["Text"] for b in blocks if b["BlockType"] == "LINE"]
tables = [b for b in blocks if b["BlockType"] == "TABLE"]
cells = [b for b in blocks if b["BlockType"] == "CELL"]

print(response["JobStatus"], "-", response["DocumentMetadata"]["Pages"], "page")
print(len(lines), "lines; first:", lines[0])
print(len(tables), "tables,", len(cells), "cells")
