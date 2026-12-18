"""Render the bounded M3.01 stack. No credentials, SDK or deployment calls."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

STACK = "platform-m3-sandbox"
GROUP = "/platform/" + STACK
SERVICE = "orders-api"
ROLES = ("Portal", "Api", "Worker")


def settings():
    return json.loads(Path(__file__).with_name("local.json").read_text())


def render(cfg, now):
    if not re.fullmatch(r"[0-9]{12}", cfg["account"]) or not re.fullmatch(
        r"[a-z]{2}-[a-z]+-[0-9]", cfg["region"]
    ):
        raise ValueError("Expected one AWS account and region")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", cfg["owner"]):
        raise ValueError("Missing sandbox owner")
    if (
        not cfg["identity_provider"].startswith("https://")
        or not cfg["github_installation"].strip()
    ):
        raise ValueError("Record sandbox identity and repository scope")
    if (
        type(cfg["lifetime_minutes"]) is not int
        or not 1 <= cfg["lifetime_minutes"] <= 60
    ):
        raise ValueError("Deadline must be within one hour")
    if (
        cfg["log_retention_days"] != 1
        or type(cfg["budget_usd"]) is not int
        or cfg["budget_usd"] < 0
    ):
        raise ValueError("Specify a nonnegative budget and one-day retention")
    expires = now + timedelta(minutes=cfg["lifetime_minutes"])
    tags = [
        {"Key": "Project", "Value": STACK},
        {"Key": "Owner", "Value": cfg["owner"]},
        {
            "Key": "ExpiresAt",
            "Value": expires.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    ]
    ecs = "arn:aws:ecs:" + cfg["region"] + ":" + cfg["account"]
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "ecs-tasks.amazonaws.com"},
                "Action": "sts:AssumeRole",
                "Condition": {
                    "StringEquals": {"aws:SourceAccount": cfg["account"]},
                    "ArnLike": {"aws:SourceArn": ecs + ":*"},
                },
            }
        ],
    }
    resources = {
        "Logs": {
            "Type": "AWS::Logs::LogGroup",
            "Properties": {
                "LogGroupName": GROUP,
                "RetentionInDays": cfg["log_retention_days"],
                "Tags": tags,
            },
        },
        "Cluster": {
            "Type": "AWS::ECS::Cluster",
            "Properties": {"ClusterName": STACK, "Tags": tags},
        },
    }
    for role in ROLES:
        rule = {"Effect": "Deny", "Action": "*", "Resource": "*"}
        if role == "Worker":
            rule = {
                "Effect": "Allow",
                "Action": "ecs:UpdateService",
                "Resource": ecs + ":service/" + STACK + "/" + SERVICE,
                "Condition": {
                    "ArnLike": {
                        "ecs:task-definition": ecs
                        + ":task-definition/"
                        + STACK
                        + "-orders:*"
                    }
                },
            }
        resources[role] = {
            "Type": "AWS::IAM::Role",
            "Properties": {
                "RoleName": STACK + "-" + role.lower(),
                "AssumeRolePolicyDocument": trust,
                "Policies": [
                    {
                        "PolicyName": "DeploymentScope",
                        "PolicyDocument": {
                            "Version": "2012-10-17",
                            "Statement": [rule],
                        },
                    }
                ],
                "Tags": tags,
            },
        }
    return {"AWSTemplateFormatVersion": "2010-09-09", "Resources": resources}


if __name__ == "__main__":
    print(json.dumps(render(settings(), datetime.now(UTC)), indent=2))
