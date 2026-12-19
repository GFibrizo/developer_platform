"""Apply, verify and remove the M3.01 sandbox on AWS Emulator only."""

import json
import time
from datetime import UTC, datetime

from botocore.exceptions import ClientError
from emulator import REGION, client, running
from template import GROUP, ROLES, SERVICE, STACK, render, settings


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def inventory(iam, ecs, logs):
    # Compare complete sets so a differently named leaked resource is visible too.
    return {
        "roles": {
            r["RoleName"]
            for page in iam.get_paginator("list_roles").paginate()
            for r in page["Roles"]
        },
        "clusters": {
            arn
            for page in ecs.get_paginator("list_clusters").paginate()
            for arn in page["clusterArns"]
        },
        "logs": {
            g["logGroupName"]
            for page in logs.get_paginator("describe_log_groups").paginate()
            for g in page["logGroups"]
        },
    }


def wait_stack(cf, deleting=False, *, stack=STACK):
    for _ in range(60):
        try:
            result = cf.describe_stacks(StackName=stack)["Stacks"][0]
        except ClientError as exc:
            error = exc.response["Error"]
            if (
                deleting
                and error["Code"] == "ValidationError"
                and "does not exist" in error["Message"]
            ):
                return
            raise
        status = result["StackStatus"]
        if status == ("DELETE_COMPLETE" if deleting else "CREATE_COMPLETE"):
            return
        require(not status.endswith("FAILED") and "ROLLBACK" not in status, status)
        time.sleep(0.25)
    raise TimeoutError("CloudFormation did not reach the expected state")


def permissions(iam, resources, roles=ROLES):
    prefix = f"arn:aws:ecs:{REGION}:000000000000:"
    target = prefix + f"service/{STACK}/{SERVICE}"
    revision = prefix + f"task-definition/{STACK}-orders:1"
    for role in roles:
        name = resources[role]["Properties"]["RoleName"]
        arn = iam.get_role(RoleName=name)["Role"]["Arn"]

        def decision(service, task, action="ecs:UpdateService", principal=arn):
            result = iam.simulate_principal_policy(
                PolicySourceArn=principal,
                ActionNames=[action],
                ResourceArns=[service],
                ContextEntries=[
                    {
                        "ContextKeyName": "ecs:task-definition",
                        "ContextKeyValues": [task],
                        "ContextKeyType": "string",
                    }
                ],
            )["EvaluationResults"]
            require(
                len(result) == 1 and result[0]["EvalResourceName"] == service,
                "Incomplete IAM simulation",
            )
            return result[0]["EvalDecision"]

        expected = {
            "Worker": "allowed",
            "Portal": "explicitDeny",
            "Api": "explicitDeny",
        }.get(role, "implicitDeny")
        actual = decision(target, revision)
        require(actual == expected, f"{role} update returned {actual}")
        for result in (
            decision(target + "-other", revision),
            decision(target, revision.replace("-orders:", "-other:")),
            decision(target, revision, "ecs:DeleteService"),
        ):
            require(
                result in {"implicitDeny", "explicitDeny"},
                f"{role} exceeded deployment scope",
            )
        print(
            f"IAM simulation · {role} · update {actual} · wrong service, wrong family and delete denied"
        )


def rehearse():
    cfg = settings()
    now = datetime.now(UTC)
    require(
        cfg["account"] == "000000000000"
        and cfg["region"] == REGION
        and cfg["budget_usd"] == 0,
        "Only the zero-cost emulator fixture is accepted",
    )
    template = render(cfg, now)
    resources = template["Resources"]
    tags = resources["Logs"]["Properties"]["Tags"]
    require(set(resources) == {"Logs", "Cluster", *ROLES}, "Unexpected resource count")
    require(
        client("sts").get_caller_identity()["Account"] == cfg["account"],
        "Wrong account",
    )
    cf, iam, ecs, logs = (
        client(service) for service in ("cloudformation", "iam", "ecs", "logs")
    )
    before = inventory(iam, ecs, logs)
    require(not cf.list_stacks()["StackSummaries"], "Expected a fresh instance")
    print("Sandbox", json.dumps(cfg, sort_keys=True), tags[-1]["Value"])
    try:
        cf.create_stack(
            StackName=STACK,
            TemplateBody=json.dumps(template),
            Tags=tags,
            Capabilities=["CAPABILITY_NAMED_IAM"],
            TimeoutInMinutes=cfg["lifetime_minutes"],
        )
        wait_stack(cf)
        saved = cf.list_stack_resources(StackName=STACK)["StackResourceSummaries"]
        require(
            {
                r["LogicalResourceId"]
                for r in saved
                if r["ResourceStatus"] == "CREATE_COMPLETE"
            }
            == set(resources)
            and len(saved) == 5,
            "CloudFormation resource mismatch",
        )
        groups = logs.describe_log_groups(logGroupNamePrefix=GROUP)["logGroups"]
        require(
            len(groups) == 1 and groups[0]["retentionInDays"] == 1,
            "Missing one-day log retention",
        )
        cluster = ecs.describe_clusters(clusters=[STACK], include=["TAGS"])["clusters"][
            0
        ]
        require(
            cluster["status"] == "ACTIVE"
            and all(
                cluster[key] == 0
                for key in (
                    "runningTasksCount",
                    "pendingTasksCount",
                    "activeServicesCount",
                )
            ),
            "Expected an empty cluster",
        )
        expected = {tag["Key"]: tag["Value"] for tag in tags}
        observed = [
            logs.list_tags_for_resource(resourceArn=groups[0]["logGroupArn"])["tags"],
            {t["key"]: t["value"] for t in cluster["tags"]},
        ]
        for role in ROLES:
            name = resources[role]["Properties"]["RoleName"]
            observed.append(
                {
                    t["Key"]: t["Value"]
                    for t in iam.list_role_tags(RoleName=name)["Tags"]
                }
            )
        require(
            all(expected.items() <= actual.items() for actual in observed),
            "Missing resource tags",
        )
        print("CREATE_COMPLETE · 5 tagged resources · 0 tasks · 1 day retention")
        permissions(iam, resources)
    finally:
        cf.delete_stack(StackName=STACK)
        wait_stack(cf, deleting=True)
        after = inventory(iam, ecs, logs)
        leftovers = {key: sorted(after[key] - before[key]) for key in before}
        print("Inventory after deletion", json.dumps(leftovers, sort_keys=True))
        require(before == after, "Inventory changed after teardown")
        require(
            all(
                item["StackStatus"] == "DELETE_COMPLETE"
                for item in cf.list_stacks()["StackSummaries"]
            ),
            "Stack still present",
        )
    print("M3.01 local rehearsal passed")


if __name__ == "__main__":
    with running():
        rehearse()
