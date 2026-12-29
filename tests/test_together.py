"""Textract together with the S3, SNS and SQS simulators of the same family, and its answers read by the two libraries
AWS offers for them.

Written as stories (mockkit): Given / When / Then."""
import json
import sys
from pathlib import Path

import pytest
from mockkit.story import feature

for needed in ("boto3", "pdfplumber", "reportlab", "pypdf"):
    pytest.importorskip(needed)
import boto3  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import tools.recorder.cases_papers  # noqa: E402, F401  (adds the papers to the documents)
from textract_simulator import Simulator  # noqa: E402
from tools.recorder.documents import document  # noqa: E402

pytestmark = feature("Together with other tools")
KW = {"region_name": "us-east-1", "aws_access_key_id": "test", "aws_secret_access_key": "test"}


def test_upload_start_message_result(story):
    """The usual serverless flow: a file in S3, a job, a message through SNS into SQS, the result from the API and from S3."""
    s3_sim, sns_sim, sqs_sim = (pytest.importorskip(m) for m in ("s3_simulator", "sns_simulator", "sqs_simulator"))
    with s3_sim.Simulator(), sqs_sim.Simulator() as queues, sns_sim.Simulator(sqs=queues):
        s3, sns, sqs = (boto3.client(n, **KW) for n in ("s3", "sns", "sqs"))
        story.given("a bucket with an invoice, and a topic that delivers to a queue")
        s3.create_bucket(Bucket="inbox")
        s3.put_object(Bucket="inbox", Key="invoice.pdf", Body=document("invoice"))
        url = sqs.create_queue(QueueName="done")["QueueUrl"]
        arn = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        topic = sns.create_topic(Name="textract")["TopicArn"]
        sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=arn)
        with Simulator(s3=s3, sns=sns, in_progress=0):
            textract = boto3.client("textract", **KW)
            place = {"S3Object": {"Bucket": "inbox", "Name": "invoice.pdf"}}
            with story.when("an analysis job and an expense job are started"):
                job = textract.start_document_analysis(
                    DocumentLocation=place, FeatureTypes=["TABLES"], JobTag="july", OutputConfig={"S3Bucket": "inbox", "S3Prefix": "out"},
                    NotificationChannel={"SNSTopicArn": topic, "RoleArn": "arn:aws:iam::123456789012:role/textract"})["JobId"]
                expense = textract.start_expense_analysis(
                    DocumentLocation=place, NotificationChannel={"SNSTopicArn": topic, "RoleArn": "arn:aws:iam::123456789012:role/textract"})["JobId"]
            with story.then("the queue holds one message for each, with the job, its status and the document"):
                got = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10).get("Messages", [])
                messages = {m["JobId"]: m for m in (json.loads(json.loads(g["Body"])["Message"]) for g in got)}
                assert set(messages) == {job, expense}
                assert (messages[job]["Status"], messages[job]["API"], messages[job]["JobTag"]) == ("SUCCEEDED", "StartDocumentAnalysis", "july")
                assert messages[job]["DocumentLocation"] == {"S3ObjectName": "invoice.pdf", "S3Bucket": "inbox"}
            with story.then("the answer of the API and the file in S3 hold the same words"):
                words = lambda blocks: [b["Text"] for b in blocks if b["BlockType"] == "WORD"]
                blocks = textract.get_document_analysis(JobId=job)["Blocks"]
                stored = json.loads(s3.get_object(Bucket="inbox", Key=f"out/{job}/1")["Body"].read())
                assert words(blocks) and words(stored["Blocks"])[:len(words(blocks))] == words(blocks)
            with story.then("the expense job found the total"):
                fields = textract.get_expense_analysis(JobId=expense)["ExpenseDocuments"][0]["SummaryFields"]
                assert {f["Type"]["Text"]: f["ValueDetection"]["Text"] for f in fields}["TOTAL"] == "$31,544.60"


def test_aws_libraries_read_the_answers(story):
    """textractor and trp, the libraries AWS offers, read invoices, identity papers, queries and signatures."""
    parser = pytest.importorskip("textractor.parsers.response_parser")
    trp = pytest.importorskip("trp")
    trp2 = pytest.importorskip("trp.trp2")
    expense, ident = pytest.importorskip("trp.trp2_expense"), pytest.importorskip("trp.trp2_analyzeid")
    with Simulator():
        t = boto3.client("textract", **KW)
        story.given("the simulator's answers for an invoice, a licence and two questions")
        bill = t.analyze_expense(Document={"Bytes": document("paper_tax_invoice")})
        card = t.analyze_id(DocumentPages=[{"Bytes": document("paper_licence_oregon")}])
        asked = t.analyze_document(Document={"Bytes": document("invoice")}, FeatureTypes=["QUERIES", "TABLES"],
                                   QueriesConfig={"Queries": [{"Text": "What is the invoice number?", "Alias": "NUMBER"}]})
    with story.when("textractor reads them"):
        found, person, query = parser.parse(bill).expense_documents[0], parser.parse(card), parser.parse(asked)
    with story.then("it finds the total, the name and the answer"):
        assert "TOTAL" in str(found.summary_fields)
        assert person.identity_documents[0].get("FIRST_NAME") == "IDA"
        assert str(query.queries[0].result) == "INV-2025-0318"
    with story.when("trp reads them"):
        expenses = expense.TAnalyzeExpenseDocumentSchema().load(bill)
        names = ident.TAnalyzeIdDocumentSchema().load(card).get_values_as_list()
        for b in asked["Blocks"]:                   # trp2 knows no RotationAngle, and refuses real answers that have it too
            (b.get("Geometry") or {}).pop("RotationAngle", None)
        doc = trp2.TDocumentSchema().load(asked)
    with story.then("it finds them too"):
        assert expenses.expenses_documents
        assert any("IDA" in row for row in names)
        assert doc.get_query_answers(page=doc.pages[0]) == [["What is the invoice number?", "NUMBER", "INV-2025-0318"]]
        assert trp.Document(asked).pages[0].tables
