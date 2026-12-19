"""M3.04 checks against the pinned loopback emulator, never a shared account."""

import unittest
from datetime import UTC, datetime, timedelta

from emulator import client, running
from pilot import apply, apply_stack, connect
from pilot_template import COMMANDS, IMAGES, PORTS, SUBNETS, pilot, workloads
from sandbox import permissions
from template import GROUP, ROLES, STACK, settings


class Pilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(running())
        cls.now = datetime.now(UTC)
        cls.ids, cls.db, cls.version = apply(cls.now)

    def test_private_network(self):
        ec2 = client("ec2")
        ids = self.ids
        subnets = ec2.describe_subnets(SubnetIds=[ids[key] for key in SUBNETS])[
            "Subnets"
        ]
        self.assertEqual(len({s["AvailabilityZone"] for s in subnets}), 2)
        self.assertTrue(
            all(
                s["VpcId"] == ids["Vpc"] and not s["MapPublicIpOnLaunch"]
                for s in subnets
            )
        )
        (routes,) = ec2.describe_route_tables(RouteTableIds=[ids["PrivateRoutes"]])[
            "RouteTables"
        ]
        self.assertFalse(
            any(
                row.get("DestinationCidrBlock") == "0.0.0.0/0"
                for row in routes["Routes"]
            )
        )
        endpoints = ec2.describe_vpc_endpoints()["VpcEndpoints"]
        self.assertEqual(
            {ep["ServiceName"].split(".", 3)[-1] for ep in endpoints},
            {"ecr.api", "ecr.dkr", "ecs", "logs", "secretsmanager", "s3"},
        )
        for ep in endpoints:
            self.assertEqual(ep["VpcId"], ids["Vpc"])
            if ep["VpcEndpointType"] == "Interface":
                self.assertTrue(ep["PrivateDnsEnabled"])
                self.assertEqual(
                    [g["GroupId"] for g in ep["Groups"]], [ids["Endpoints"]]
                )
        for group, allowed in {
            "Ingress": {("Clients", 80)},
            "PortalNet": {("Ingress", 3000)},
            "ApiNet": {("Ingress", 8000)},
            "WorkerNet": set(),
            "DatabaseNet": {("ApiNet", 5432), ("WorkerNet", 5432)},
        }.items():
            (record,) = ec2.describe_security_groups(GroupIds=[ids[group]])[
                "SecurityGroups"
            ]
            sources = set()
            for rule in record["IpPermissions"]:
                self.assertEqual(rule["IpProtocol"], "tcp")
                self.assertEqual(rule["FromPort"], rule["ToPort"])
                self.assertFalse(
                    rule["IpRanges"] or rule["Ipv6Ranges"] or rule["PrefixListIds"]
                )
                sources.update(
                    (g["GroupId"], rule["FromPort"]) for g in rule["UserIdGroupPairs"]
                )
            self.assertEqual(sources, {(ids[k], port) for k, port in allowed})

    def test_ingress_and_delivery(self):
        elb = client("elbv2")
        ids = self.ids
        rules = elb.describe_rules(ListenerArn=ids["Listener"])["Rules"]
        self.assertEqual(len(rules), 3)
        (default,) = [r for r in rules if r["IsDefault"]]
        self.assertEqual(
            default["Actions"][0]["FixedResponseConfig"]["StatusCode"], "404"
        )
        for name, port in PORTS.items():
            (rule,) = [r for r in rules if r["RuleArn"] == ids[name + "Route"]]
            self.assertEqual(rule["Actions"][0]["TargetGroupArn"], ids[name + "Target"])
            conditions = {item["Field"]: item["Values"] for item in rule["Conditions"]}
            self.assertEqual(conditions["host-header"], ["platform.pilot.internal"])
            self.assertEqual(
                conditions["path-pattern"],
                ["/", "/_next/*"] if name == "Portal" else ["/api/v1/*"],
            )
            (tg,) = elb.describe_target_groups(TargetGroupArns=[ids[name + "Target"]])[
                "TargetGroups"
            ]
            self.assertEqual((tg["TargetType"], tg["Port"]), ("ip", port))
            self.assertEqual(
                elb.describe_target_health(TargetGroupArn=ids[name + "Target"])[
                    "TargetHealthDescriptions"
                ],
                [],
            )
        repos = client("ecr").describe_repositories()["repositories"]
        self.assertEqual(
            {r["repositoryName"] for r in repos},
            {ids[k + "Repo"] for k in ("Portal", "Backend", "App")},
        )
        self.assertTrue(all(r["imageTagMutability"] == "IMMUTABLE" for r in repos))
        (project,) = client("codebuild").batch_get_projects(names=[ids["Project"]])[
            "projects"
        ]
        self.assertEqual(
            (project["concurrentBuildLimit"], project["timeoutInMinutes"]), (1, 5)
        )
        self.assertFalse(project["environment"]["privilegedMode"])
        self.assertEqual(project["source"]["type"], "NO_SOURCE")
        self.assertTrue(project["serviceRole"].endswith("/" + ids["Build"]))
        (alarm,) = client("cloudwatch").describe_alarms()["MetricAlarms"]
        self.assertEqual(alarm["AlarmName"], ids["UnhealthyApi"])
        (group,) = client("logs").describe_log_groups(logGroupNamePrefix=GROUP)[
            "logGroups"
        ]
        self.assertEqual(group["retentionInDays"], 1)

    def services(self):
        ecs = client("ecs")
        ids = self.ids
        response = ecs.describe_services(
            cluster=STACK, services=[name.lower() for name in ROLES]
        )
        self.assertFalse(response["failures"])
        deployments = {}
        for service in response["services"]:
            name = service["serviceName"].capitalize()
            self.assertEqual(service["serviceArn"], ids[name + "Service"])
            self.assertEqual(service["taskDefinition"], ids[name + "Task"])
            self.assertEqual(
                (
                    service["launchType"],
                    service["desiredCount"],
                    service["runningCount"],
                ),
                ("FARGATE", 1, 0),
            )
            net = service["networkConfiguration"]["awsvpcConfiguration"]
            self.assertEqual(net["assignPublicIp"], "DISABLED")
            self.assertEqual(set(net["subnets"]), {ids[s] for s in SUBNETS})
            self.assertEqual(net["securityGroups"], [ids[name + "Net"]])
            task = ecs.describe_task_definition(
                taskDefinition=service["taskDefinition"]
            )["taskDefinition"]
            self.assertTrue(task["taskRoleArn"].endswith("/" + ids[name]))
            kind = "Portal" if name == "Portal" else "Backend"
            self.assertTrue(
                task["executionRoleArn"].endswith("/" + ids[kind + "Execution"])
            )
            (c,) = task["containerDefinitions"]
            self.assertEqual(c["image"], IMAGES[kind.lower()])
            self.assertEqual(c["command"], COMMANDS[name])
            env = {e["name"]: e["value"] for e in c["environment"]}
            self.assertEqual(env.pop("PLATFORM_MODE"), "pilot")
            if name == "Portal":
                self.assertFalse(env or c.get("secrets"))
            else:
                self.assertEqual(set(env), {"DATABASE_URL"})
                self.assertTrue(
                    env["DATABASE_URL"].startswith(
                        "postgresql+psycopg://platform_app@db.pilot.internal/"
                    )
                )
                self.assertEqual(
                    c["secrets"],
                    [
                        {
                            "name": "PGPASSWORD",
                            "valueFrom": ids["AppCredential"] + ":::" + self.version,
                        }
                    ],
                )
            if name == "Worker":
                self.assertFalse(service["loadBalancers"] or c["portMappings"])
            else:
                self.assertEqual(
                    [r["targetGroupArn"] for r in service["loadBalancers"]],
                    [ids[name + "Target"]],
                )
            deployments[name] = [d["id"] for d in service["deployments"]]
            self.assertTrue(deployments[name])
        self.assertEqual(set(deployments), set(ROLES))
        return deployments

    def test_reapply(self):
        before = self.services()

        def connection():
            password = client("secretsmanager").get_secret_value(
                SecretId=self.ids["AppCredential"], VersionId=self.version
            )["SecretString"]
            return connect(self.db, "platform_app", password)

        with connection() as db:
            db.execute(
                "CREATE TABLE reapply (id integer PRIMARY KEY, marker text NOT NULL)"
            )
            db.execute("INSERT INTO reapply VALUES (1,'retained')")
        ids, db, version = apply(self.now + timedelta(seconds=30))
        self.assertEqual(ids, self.ids)
        self.assertEqual(db["DbiResourceId"], self.db["DbiResourceId"])
        self.assertEqual(db["Endpoint"], self.db["Endpoint"])
        self.assertEqual(version, self.version)
        self.assertEqual(before, self.services())
        with connection() as db:
            self.assertEqual(
                db.execute("SELECT marker FROM reapply WHERE id=1").fetchone(),
                ("retained",),
            )
        print(
            f"M3.04 · {len(ids)} stack resources · unchanged deployments, DB row and secret · 3 desired, 0 running"
        )

    def test_role_boundaries(self):
        iam = client("iam")
        roles = (*ROLES, "Build", "PortalExecution", "BackendExecution")
        permissions(iam, pilot(settings(), self.now)["Resources"], roles)
        for name in roles:
            arn = iam.get_role(RoleName=self.ids[name])["Role"]["Arn"]
            for resource in (
                self.ids["AppCredential"],
                self.db["MasterUserSecret"]["SecretArn"],
            ):
                (result,) = iam.simulate_principal_policy(
                    PolicySourceArn=arn,
                    ActionNames=["secretsmanager:GetSecretValue"],
                    ResourceArns=[resource],
                )["EvaluationResults"]
                self.assertEqual(
                    result["EvalDecision"] == "allowed",
                    name == "BackendExecution"
                    and resource == self.ids["AppCredential"],
                    name,
                )

    def test_expiry(self):
        with self.assertRaisesRegex(RuntimeError, "expired"):
            apply(self.now + timedelta(minutes=settings()["lifetime_minutes"]))

    def test_changed_definition_requires_review(self):
        template = pilot(settings(), self.now)
        logs = template["Resources"]["Logs"]["Properties"]
        logs["RetentionInDays"] = 7
        with self.assertRaisesRegex(RuntimeError, "Review changed definition"):
            apply_stack(client("cloudformation"), STACK, template, logs["Tags"])

    def test_fixture_boundaries(self):
        with self.assertRaisesRegex(RuntimeError, "non-loopback"):
            connect({"Endpoint": {"Address": "db.example.invalid"}}, "", "")
        for image in (
            "registry:5000/local:latest",
            "localhost:5000/app@sha256:" + "a" * 64,
            IMAGES["portal"].replace("000000000000", "123456789012"),
            IMAGES["backend"],
            IMAGES["portal"].split("@")[0] + ":latest",
        ):
            with self.assertRaises(ValueError):
                workloads(self.ids, self.version, dict(IMAGES, portal=image))
        with self.assertRaises(ValueError):
            workloads(self.ids, "AWSCURRENT", IMAGES)
        for changes in (
            {"account": "123456789012"},
            {"region": "us-west-2"},
            {"budget_usd": 1},
        ):
            with self.assertRaises(ValueError):
                pilot(dict(settings(), **changes), self.now)
