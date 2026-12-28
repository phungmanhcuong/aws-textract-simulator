"""What became of the query jobs that were accepted against my expectation (see cases_signatures.py)."""
Q = "${s3:one}"


def job(name, queries, pages=1):
    return [{"name": name, "op": "start_document_analysis", "expect": "ok", "pages": pages, "params": {
        "DocumentLocation": {"S3Object": {"Bucket": "${bucket}", "Name": Q}}, "FeatureTypes": ["QUERIES"], "QueriesConfig": {"Queries": queries}}},
            {"name": name + "_result", "op": "get_document_analysis", "expect": "ok", "wait": True, "params": {"JobId": "${job:%s}" % name}}]


CASES = [*job("thirty", [{"Text": f"What is the price of item {i}?"} for i in range(30)]),
         *job("thirty_one", [{"Text": f"What is the price of item {i}?"} for i in range(31)]),
         *job("thirty_one_on_two_pages", [{"Text": f"What is the price of item {i}?", "Pages": ["1" if i < 20 else "2"]} for i in range(31)]),
         *job("same_text_twice", [{"Text": "What is it?"}, {"Text": "what is it? "}])]
