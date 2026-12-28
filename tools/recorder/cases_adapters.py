"""Adapters, adapter versions and tags. Nothing is trained: the only version made has a manifest that cannot be used.
`expect` was written before the first recording (2026-12-28)."""
INVALID, VALIDATION, NOTFOUND = "InvalidParameterException", "ValidationException", "ResourceNotFoundException"
CASES: list = []
QF = ["QUERIES"]


def case(name, op, expect, after=None, wait=False, **params):
    CASES.append({"name": name, "op": op, "expect": expect, "params": params, "keep": "full",
                  **({"after": after} if after else {}), **({"wait": True} if wait else {})})


A = "${out:create.AdapterId}"
ARN = "arn:aws:textract:us-east-1:${account}:/adapters/" + A      # the first recording used :adapter/ID, which is refused
case("create", "create_adapter", "ok", AdapterName="simtest-${run}-a", FeatureTypes=QF, Description="first", AutoUpdate="DISABLED",
     Tags={"team": "tools"}, ClientRequestToken="a-${run}")
case("create_same_token", "create_adapter", "ok", ["create"], AdapterName="simtest-${run}-a", FeatureTypes=QF, Description="first",
     AutoUpdate="DISABLED", Tags={"team": "tools"}, ClientRequestToken="a-${run}")
case("create_token_other", "create_adapter", "IdempotentParameterMismatchException", ["create"], AdapterName="simtest-${run}-z",
     FeatureTypes=QF, ClientRequestToken="a-${run}")
case("create_same_name", "create_adapter", "ConflictException", ["create"], AdapterName="simtest-${run}-a", FeatureTypes=QF)
case("create_tables", "create_adapter", INVALID, AdapterName="simtest-${run}-t", FeatureTypes=["TABLES"])
case("create_no_features", "create_adapter", INVALID, AdapterName="simtest-${run}-n", FeatureTypes=[])
case("create_two_features", "create_adapter", INVALID, AdapterName="simtest-${run}-2", FeatureTypes=["QUERIES", "FORMS"])
case("create_bad_name", "create_adapter", INVALID, AdapterName="a b", FeatureTypes=QF)
case("create_long_name", "create_adapter", INVALID, AdapterName="a" * 129, FeatureTypes=QF)
case("create_bad_auto", "create_adapter", INVALID, AdapterName="simtest-${run}-x", FeatureTypes=QF, AutoUpdate="YES")
case("create_defaults", "create_adapter", "ok", ["create"], AdapterName="simtest-${run}-b", FeatureTypes=QF)
case("get_defaults", "get_adapter", "ok", AdapterId="${out:create_defaults.AdapterId}")
case("get", "get_adapter", "ok", AdapterId=A)
case("get_unknown", "get_adapter", NOTFOUND, AdapterId="000000000000")
case("get_bad_id", "get_adapter", VALIDATION, AdapterId="not an id at all")
case("list", "list_adapters", "ok", ["create", "create_defaults"])
case("list_one", "list_adapters", "ok", ["create", "create_defaults"], MaxResults=1)
case("list_two", "list_adapters", "ok", MaxResults=1, NextToken="${next:list_one}")
case("list_bad_token", "list_adapters", INVALID, NextToken="bogus")
case("list_too_many", "list_adapters", INVALID, MaxResults=1001)
case("list_future", "list_adapters", "ok", ["create", "create_defaults"], AfterCreationTime="2100-01-01T00:00:00Z")
case("update", "update_adapter", "ok", ["get", "list", "list_one"], AdapterId=A, Description="second", AutoUpdate="ENABLED")
case("update_name_taken", "update_adapter", "ConflictException", ["update"], AdapterId=A, AdapterName="simtest-${run}-b")
case("update_unknown", "update_adapter", NOTFOUND, AdapterId="000000000000", Description="x")
case("update_nothing", "update_adapter", INVALID, ["update"], AdapterId=A)
case("tags", "list_tags_for_resource", "ok", ["create"], ResourceARN=ARN)
case("tag", "tag_resource", "ok", ["tags"], ResourceARN=ARN, Tags={"team": "docs", "stage": "test"})
case("tags_after", "list_tags_for_resource", "ok", ["tag"], ResourceARN=ARN)
case("untag", "untag_resource", "ok", ["tags_after"], ResourceARN=ARN, TagKeys=["team", "none"])
case("tags_last", "list_tags_for_resource", "ok", ["untag"], ResourceARN=ARN)
case("tags_unknown", "list_tags_for_resource", NOTFOUND, ResourceARN="arn:aws:textract:us-east-1:${account}:/adapters/000000000000")
case("tags_other_form", "list_tags_for_resource", VALIDATION, ResourceARN="arn:aws:textract:us-east-1:${account}:adapter/" + A)
case("tags_bad_arn", "list_tags_for_resource", INVALID, ResourceARN="nope")
case("tag_aws_prefix", "tag_resource", INVALID, ["create"], ResourceARN=ARN, Tags={"aws:x": "1"})
case("tag_51", "tag_resource", "ServiceQuotaExceededException", ["tags_last"], ResourceARN=ARN, Tags={f"k{i}": "v" for i in range(51)})
OUT = {"S3Bucket": "${bucket}", "S3Prefix": "adapter"}
case("version_missing_manifest", "create_adapter_version", "InvalidS3ObjectException", ["update_nothing"], AdapterId=A,
     DatasetConfig={"ManifestS3Object": {"Bucket": "${bucket}", "Name": "none"}}, OutputConfig=OUT)
case("version_no_manifest", "create_adapter_version", INVALID, ["update_nothing"], AdapterId=A, DatasetConfig={}, OutputConfig=OUT)
case("version_unknown_adapter", "create_adapter_version", NOTFOUND, AdapterId="000000000000",
     DatasetConfig={"ManifestS3Object": {"Bucket": "${bucket}", "Name": "${s3:garbage}"}}, OutputConfig=OUT)
case("version", "create_adapter_version", "ok", ["update_nothing"], AdapterId=A,
     DatasetConfig={"ManifestS3Object": {"Bucket": "${bucket}", "Name": "${s3:garbage}"}}, OutputConfig=OUT, Tags={"v": "1"})
case("version_get_first", "get_adapter_version", "ok", AdapterId=A, AdapterVersion="${out:version.AdapterVersion}")
case("version_get", "get_adapter_version", "ok", ["version_get_first"], True, AdapterId=A, AdapterVersion="${out:version.AdapterVersion}")
case("version_get_unknown", "get_adapter_version", NOTFOUND, ["create"], AdapterId=A, AdapterVersion="77")
case("version_list", "list_adapter_versions", "ok", ["version_get"], AdapterId=A)
case("version_list_all", "list_adapter_versions", "ok", ["version_get"])
case("version_list_unknown", "list_adapter_versions", NOTFOUND, AdapterId="000000000000")
case("version_tags", "list_tags_for_resource", "ok", ["version_get"], ResourceARN=ARN + "/versions/${out:version.AdapterVersion}")
case("version_delete_unknown", "delete_adapter_version", NOTFOUND, ["create"], AdapterId=A, AdapterVersion="77")
case("version_delete", "delete_adapter_version", "ok", ["version_list", "version_list_all", "version_tags"], AdapterId=A,
     AdapterVersion="${out:version.AdapterVersion}")
case("version_after_delete", "get_adapter_version", NOTFOUND, ["version_delete"], AdapterId=A, AdapterVersion="${out:version.AdapterVersion}")
case("delete", "delete_adapter", "ok", ["version_after_delete", "tag_51", "update_name_taken", "version_missing_manifest", "version_no_manifest",
                                        "tag_aws_prefix", "version_get_unknown", "version_delete_unknown", "list_two", "list_future",
                                        "create_same_name", "create_same_token", "create_token_other"], AdapterId=A)
case("get_after_delete", "get_adapter", NOTFOUND, ["delete"], AdapterId=A)
case("delete_again", "delete_adapter", NOTFOUND, ["delete"], AdapterId=A)
case("delete_defaults", "delete_adapter", "ok", ["delete", "get_defaults"], AdapterId="${out:create_defaults.AdapterId}")


def cleanup_real(tx, ctx):
    """Delete every adapter this run made, whatever happened."""
    for a in tx.list_adapters().get("Adapters", []):
        if a["AdapterName"].startswith("simtest-" + ctx["run"]):
            for v in tx.list_adapter_versions(AdapterId=a["AdapterId"]).get("AdapterVersions", []):
                tx.delete_adapter_version(AdapterId=a["AdapterId"], AdapterVersion=v["AdapterVersion"])
            tx.delete_adapter(AdapterId=a["AdapterId"])
    left = [a["AdapterName"] for a in tx.list_adapters().get("Adapters", []) if a["AdapterName"].startswith("simtest-")]
    print("adapters left:", left)
