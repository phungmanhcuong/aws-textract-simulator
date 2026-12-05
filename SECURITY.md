# Security

## Documents and the OCR callback

The simulator reads documents locally and makes no network call. The one exception is the `ocr_images` function you
pass: pictures and scanned PDF pages are handed to it, and it sends them wherever you wrote it to send them (for
example Amazon Textract). Leave it out to keep every byte on the machine; a PDF with scanned pages then raises
`UnsupportedFormatError` instead of being sent anywhere.

Documents from untrusted sources are parsed by `python-docx` (which uses `lxml`) and `pdfplumber` (`pdfminer.six`,
`pypdfium2`). Keep those packages up to date and apply your usual limits on file size and processing time.

## Fixtures

Every document in this repository is generated, with invented names and figures. Do not send real documents in an
issue; reduce the problem to a generated document first.

## Reporting a vulnerability

Please do not put exploit details in a public issue. Open an issue titled "Security contact" with no details, and
the maintainer will reply with a private channel. Then send the version or commit, what you observed, and how to
reproduce it.
