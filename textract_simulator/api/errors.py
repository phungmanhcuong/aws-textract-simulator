"""The errors real Textract answers with. Codes and messages were recorded (tests/fixtures/api)."""
from __future__ import annotations


class TextractError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.status = code, message, status


class NotSimulated(NotImplementedError):
    """The operation or option is outside what this simulator covers (see docs/limits.md)."""


INVALID = ("InvalidParameterException", "Request has invalid parameters")
UNSUPPORTED = ("UnsupportedDocumentException", "Request has unsupported document format")
NO_S3_OBJECT = ("InvalidS3ObjectException", "Unable to get object metadata from S3. Check object key, region and/or "
                                            "access permissions.")
NO_OUTPUT = ("InvalidS3ObjectException", "Amazon Textract is unable to access the S3 object or the KMS key if specified "
                                         "in the request.")
NO_KEY = ("InvalidKMSKeyException", "Amazon Textract is unable to access the S3 object using KMS key specified in the "
                                    "request.")
BAD_JOB = ("InvalidJobIdException", "Request has invalid Job Id")
BAD_TOKEN = ("InvalidParameterException", "Invalid Pagination Token In Request")
BAD_CLIENT_TOKEN = ("IdempotentParameterMismatchException", "Request has invalid Client token")
NO_DOCUMENT = ("InvalidParameterException", "Requested document should either contain bytes or s3 object.")
NO_LOCATION = ("InvalidParameterException", "Document Location parameter must contain valid bucket/name values")
EMPTY_OBJECT = ("BadDocumentException", "The document is empty")
QUERIES_PAIR = ("InvalidParameterException", "QueriesConfig must be used with QUERIES FeatureType.")
QUERIES_LIMIT = ("InvalidParameterException", "Number of queries exceeds limit.")
QUERIES_TWICE = ("InvalidParameterException", "Duplicated Query text is detected. Query text is case-insensitive and "
                                              "initial/trailing whitespaces will be ignored.")
_USAGE = "Refer to Amazon Textract Documentation for usage: https://docs.aws.amazon.com/textract/index.html."
QUERY_PAGES_SYNC = ("InvalidParameterException", "Invalid page string in Pages is detected. Pages is optional for Sync "
                                                 "API and is defaulted to 1. " + _USAGE)
QUERY_PAGES = ("InvalidParameterException", 'Invalid page string in Pages is detected. Acceptable Pages string formats: '
                                            '"*" for all pages in document; or single page format (ex: "2") and/or page '
                                            'interval format (ex: "1-5"). Page numbers must be > 0 and <= 3000. ' + _USAGE)
NO_ADAPTER = ("AccessDeniedException", "Not authorized to use the adapter version or adapter version does not exist.")
LOOP_BYTES = ("InvalidParameterException", "HumanLoop doesn’t support images supplied as raw bytes. Use an image that is "
                                           "stored in an S3 bucket and try your request again.")
LOOP_UNKNOWN = "The referenced FlowDefinition '{}' does not exist or you do not have access to it."

class JobFailure(Exception):
    """A job that was accepted and cannot be done: its StatusMessage."""


BAD_REQUEST = "INVALID_REQUEST_PARAMETER"       # too many queries, or a query for a page that is not there

# StatusMessage of a job that FAILED because of its document
BROKEN_PDF, BROKEN_IMAGE, LOCKED = "INVALID_DOCUMENT_TYPE", "INVALID_IMAGE_TYPE", "PASSWORD_PROTECTED_DOCUMENT"
