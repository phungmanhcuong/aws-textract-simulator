#!/bin/bash
# One REAL asynchronous Textract job (StartDocumentAnalysis / GetDocumentAnalysis, LAYOUT + TABLES) on a PDF, to see the
# exact async response shape. Creates a temporary private S3 bucket, uploads the PDF, runs the job, saves every raw
# GetDocumentAnalysis page (NextToken loop, MaxResults 1000) to OUT_DIR/<stem>.partN.json, then deletes the object and
# the bucket (also on failure).
# Usage: bash tools/async_job.sh my.pdf [OUT_DIR]     (AWS CLI credentials/region from your environment or config)
set -euo pipefail
PDF=$1; STEM=$(basename "$PDF" .pdf); OUT=${2:-tests/fixtures/docx/real/async}; mkdir -p "$OUT"
REGION=${AWS_REGION:-${AWS_DEFAULT_REGION:-$(aws configure get region)}}
BUCKET="textract-simulator-tmp-$(openssl rand -hex 6)"
cleanup() {
  aws s3 rm "s3://$BUCKET/$STEM.pdf" --region "$REGION" >/dev/null 2>&1 || true
  aws s3api delete-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null 2>&1 && echo "bucket deleted: $BUCKET" \
    || echo "BUCKET NOT DELETED: $BUCKET"
}
trap cleanup EXIT
if [ "$REGION" = "us-east-1" ]; then
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
else
  aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" --create-bucket-configuration "LocationConstraint=$REGION" >/dev/null
fi
echo "bucket created: $BUCKET"
aws s3 cp "$PDF" "s3://$BUCKET/$STEM.pdf" --region "$REGION" --only-show-errors
JOB=$(aws textract start-document-analysis --region "$REGION" --feature-types LAYOUT TABLES \
      --document-location "{\"S3Object\":{\"Bucket\":\"$BUCKET\",\"Name\":\"$STEM.pdf\"}}" --query JobId --output text)
echo "job: $JOB"
for i in $(seq 1 120); do
  ST=$(aws textract get-document-analysis --region "$REGION" --job-id "$JOB" --max-results 1 --query JobStatus --output text)
  [ "$ST" != "IN_PROGRESS" ] && break
  sleep 5
done
echo "status: $ST"
TOKEN=""; N=1
while :; do
  ARGS=(--region "$REGION" --job-id "$JOB" --max-results 1000 --no-paginate)
  [ -n "$TOKEN" ] && ARGS+=(--next-token "$TOKEN")
  aws textract get-document-analysis "${ARGS[@]}" > "$OUT/$STEM.part$N.json"
  TOKEN=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('NextToken',''))" "$OUT/$STEM.part$N.json")
  echo "part $N saved"
  [ -z "$TOKEN" ] && break
  N=$((N + 1))
done
