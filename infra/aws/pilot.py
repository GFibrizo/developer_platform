"""Apply a bounded M3.04 rehearsal inside one disposable AWS Emulator process."""

import json
import time
from datetime import datetime, timedelta

import psycopg
from botocore.exceptions import ClientError
from emulator import REGION, client
from pilot_template import DB_HOST, HOST, IMAGES, SUBNETS, pilot, workloads
from sandbox import require, wait_stack
from template import STACK, settings

REWRITE = [
    {
        "Type": "url-rewrite",
        "UrlRewriteConfig": {"Rewrites": [{"Regex": "^/api/(.*)$", "Replace": "/$1"}]},
    }
]


def apply_stack(cf, name, template, tags):
    """Create once. Refuse drift instead of updating or replacing resources."""
    try:
        existing = cf.get_template(StackName=name)["TemplateBody"]
    except ClientError as exc:
        error = exc.response["Error"]
        if (
            error["Code"] != "ValidationError"
            or "does not exist" not in error["Message"]
        ):
            raise
        cf.create_stack(
            StackName=name,
            TemplateBody=json.dumps(template),
            Tags=tags,
            Capabilities=["CAPABILITY_NAMED_IAM"],
            TimeoutInMinutes=10,
        )
    else:
        require(existing == template, f"Review changed definition for {name}")
    wait_stack(cf, stack=name)
    saved = cf.list_stack_resources(StackName=name)["StackResourceSummaries"]
    ids = {
        item["LogicalResourceId"]: item["PhysicalResourceId"]
        for item in saved
        if item["ResourceStatus"] == "CREATE_COMPLETE"
    }
    require(ids.keys() == template["Resources"].keys(), f"Incomplete stack {name}")
    return ids


def database(rds, ids, tags):
    # The pinned emulator lacks the CloudFormation DBSubnetGroup handler.
    subnets = [ids[s] for s in SUBNETS]
    groups = rds.describe_db_subnet_groups()["DBSubnetGroups"]
    if not any(g["DBSubnetGroupName"] == STACK for g in groups):
        rds.create_db_subnet_group(
            DBSubnetGroupName=STACK,
            DBSubnetGroupDescription="Private pilot",
            SubnetIds=subnets,
            Tags=tags,
        )
    if not rds.describe_db_instances()["DBInstances"]:
        rds.create_db_instance(
            DBInstanceIdentifier=STACK,
            DBName="platform",
            Engine="postgres",
            DBInstanceClass="db.t4g.micro",
            AllocatedStorage=20,
            StorageEncrypted=True,
            PubliclyAccessible=False,
            BackupRetentionPeriod=1,
            MasterUsername="platform_owner",
            ManageMasterUserPassword=True,
            DBSubnetGroupName=STACK,
            VpcSecurityGroupIds=[ids["DatabaseNet"]],
            Tags=tags,
        )
    for _ in range(60):
        (db,) = rds.describe_db_instances()["DBInstances"]
        if db["DBInstanceStatus"] == "available":
            break
        time.sleep(0.2)
    else:
        raise TimeoutError("Pilot database unavailable")
    require(
        db["DBInstanceIdentifier"] == STACK
        and db["Engine"] == "postgres"
        and db["StorageEncrypted"]
        and not db["PubliclyAccessible"]
        and {g["VpcSecurityGroupId"] for g in db["VpcSecurityGroups"]}
        == {ids["DatabaseNet"]}
        and {s["SubnetIdentifier"] for s in db["DBSubnetGroup"]["Subnets"]}
        == set(subnets)
        and db["Endpoint"]["Address"] == "127.0.0.1",
        "Unexpected emulator database",
    )
    return db


def connect(db, user, password):
    endpoint = db["Endpoint"]
    require(endpoint["Address"] == "127.0.0.1", "Refusing non-loopback RDS")
    # Emulator 1.0.1289 fails COMMIT after an otherwise read-only pg_roles query.
    return psycopg.connect(
        host="127.0.0.1",
        port=endpoint["Port"],
        dbname="platform",
        user=user,
        password=password,
        sslmode="require",
        connect_timeout=3,
        autocommit=True,
    )


def application_login(db, secret_arn, version):
    """Only the bootstrap connection uses the managed owner login."""
    secret = client("secretsmanager").get_secret_value(
        SecretId=db["MasterUserSecret"]["SecretArn"]
    )
    credential = json.loads(secret["SecretString"])
    password = client("secretsmanager").get_secret_value(
        SecretId=secret_arn, VersionId=version
    )["SecretString"]
    with connect(db, credential["username"], credential["password"]) as owner:
        if not owner.execute(
            "SELECT rolname FROM pg_roles WHERE rolname='platform_app'"
        ).fetchone():
            owner.execute(
                psycopg.sql.SQL("CREATE ROLE platform_app LOGIN PASSWORD {}").format(
                    psycopg.sql.Literal(password)
                )
            )
    with connect(db, "platform_app", password) as app:
        require(
            app.execute("SELECT current_user").fetchone() == ("platform_app",),
            "Wrong application login",
        )


def routes(ids, db):
    # The emulator rejects Transforms and RecordSet in CloudFormation.
    elb, dns = client("elbv2"), client("route53")
    arn = ids["ApiRoute"]
    (rule,) = elb.describe_rules(RuleArns=[arn])["Rules"]
    if not rule.get("Transforms"):
        elb.modify_rule(RuleArn=arn, Transforms=REWRITE)
    (rule,) = elb.describe_rules(RuleArns=[arn])["Rules"]
    require(rule["Transforms"] == REWRITE, "Missing /api prefix rewrite")
    (lb,) = elb.describe_load_balancers(LoadBalancerArns=[ids["IngressAlb"]])[
        "LoadBalancers"
    ]
    require(
        lb["Scheme"] == "internal" and lb["SecurityGroups"] == [ids["Ingress"]],
        "Unexpected ingress",
    )
    zone = dns.get_hosted_zone(Id=ids["Zone"])
    require(
        zone["HostedZone"]["Config"]["PrivateZone"]
        and [v["VPCId"] for v in zone["VPCs"]] == [ids["Vpc"]],
        "Expected a private zone",
    )
    records = [
        {
            "Name": HOST + ".",
            "Type": "A",
            "AliasTarget": {
                "DNSName": lb["DNSName"].rstrip(".") + ".",
                "HostedZoneId": lb["CanonicalHostedZoneId"],
                "EvaluateTargetHealth": False,
            },
        },
        {
            "Name": DB_HOST + ".",
            "Type": "A",
            "TTL": 60,
            "ResourceRecords": [{"Value": db["Endpoint"]["Address"]}],
        },
    ]

    def read():
        return dns.list_resource_record_sets(HostedZoneId=ids["Zone"])[
            "ResourceRecordSets"
        ]

    saved = read()
    missing = [
        {"Action": "CREATE", "ResourceRecordSet": row}
        for row in records
        if row not in saved
    ]
    if missing:
        dns.change_resource_record_sets(
            HostedZoneId=ids["Zone"], ChangeBatch={"Changes": missing}
        )
    saved = read()
    require(all(row in saved for row in records), "Pilot DNS mismatch")


def apply(now):
    cfg = settings()
    require(
        cfg["region"] == REGION
        and client("sts").get_caller_identity()["Account"] == cfg["account"],
        "Unexpected emulator account",
    )
    cf = client("cloudformation")
    # A second apply must use the original expiry, even across wall-clock ticks.
    start = now
    for stack in cf.describe_stacks()["Stacks"]:
        if stack["StackName"] == STACK:
            (expiry,) = [t["Value"] for t in stack["Tags"] if t["Key"] == "ExpiresAt"]
            deadline = datetime.fromisoformat(expiry)
            require(now < deadline, "Pilot rehearsal expired")
            start = deadline - timedelta(minutes=cfg["lifetime_minutes"])
    template = pilot(cfg, start)
    tags = template["Resources"]["Logs"]["Properties"]["Tags"]
    ids = apply_stack(cf, STACK, template, tags)
    db = database(client("rds"), ids, tags)
    routes(ids, db)
    secret = client("secretsmanager").describe_secret(SecretId=ids["AppCredential"])
    (version,) = [
        key
        for key, stages in secret["VersionIdsToStages"].items()
        if "AWSCURRENT" in stages
    ]
    application_login(db, ids["AppCredential"], version)
    tasks = workloads(ids, version, IMAGES)
    ids.update(apply_stack(cf, STACK + "-services", tasks, tags))
    return ids, db, version
