"""Disposable network, role and service definitions used only inside AWS Emulator."""

import json

from emulator import REGION, client

CLUSTER = "m302"
DIGEST = "sha256:" + "a" * 64
STAGE = "PRE_PRODUCTION_TRAFFIC_SHIFT"


def task(ecs, marker):
    return ecs.register_task_definition(
        family=CLUSTER,
        networkMode="awsvpc",
        requiresCompatibilities=["FARGATE"],
        cpu="256",
        memory="512",
        containerDefinitions=[
            {
                "name": "main",
                "image": f"example.invalid/app@{DIGEST}",
                "essential": True,
                "portMappings": [{"containerPort": 8080}],
                "environment": [{"name": "SETTINGS_VERSION", "value": marker}],
            }
        ],
    )["taskDefinition"]["taskDefinitionArn"]


def configuration(strategy, *, pause):
    if strategy == "ROLLING":
        return {
            "strategy": strategy,
            "minimumHealthyPercent": 100,
            "maximumPercent": 125,
        }
    config = {"strategy": strategy, "bakeTimeInMinutes": 10 if pause else 0}
    if strategy == "CANARY":
        config["canaryConfiguration"] = {
            "canaryPercent": 5.0,
            "canaryBakeTimeInMinutes": 10,
        }
    if pause:
        config["lifecycleHooks"] = [
            {
                "targetType": "PAUSE",
                "lifecycleStages": [STAGE],
                "timeoutConfiguration": {"timeoutInMinutes": 1, "action": "ROLLBACK"},
            }
        ]
    return config


def routing_role():
    iam = client("iam")
    role = iam.create_role(
        RoleName=CLUSTER,
        AssumeRolePolicyDocument=json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": {"Service": "ecs.amazonaws.com"},
                        "Action": "sts:AssumeRole",
                    }
                ],
            }
        ),
    )["Role"]
    # Local policy only. The emulator does not supply the managed ELB policy.
    iam.put_role_policy(
        RoleName=CLUSTER,
        PolicyName="route",
        PolicyDocument=json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": [
                            "elasticloadbalancing:DescribeRules",
                            "elasticloadbalancing:DescribeTargetGroups",
                            "elasticloadbalancing:DescribeListeners",
                        ],
                        "Resource": "*",
                    },
                    {
                        "Effect": "Allow",
                        "Action": "elasticloadbalancing:ModifyRule",
                        "Resource": f"arn:aws:elasticloadbalancing:{REGION}:000000000000:listener-rule/app/{CLUSTER}/*",
                    },
                ],
            }
        ),
    )
    return role["Arn"]


class Topology:
    def __init__(self):
        self.elb = client("elbv2")
        self.role = routing_role()
        ec2 = client("ec2")
        self.vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
        self.subnets = [
            ec2.create_subnet(
                VpcId=self.vpc,
                CidrBlock=f"10.0.{i}.0/24",
                AvailabilityZone=REGION + zone,
            )["Subnet"]["SubnetId"]
            for i, zone in enumerate("ab")
        ]
        probe, ingress = [
            ec2.create_security_group(GroupName=name, Description=name, VpcId=self.vpc)[
                "GroupId"
            ]
            for name in ("probe", "ingress")
        ]
        # Even the ordinary listener remains restricted for this rehearsal.
        ec2.authorize_security_group_ingress(
            GroupId=ingress,
            IpPermissions=[
                {
                    "IpProtocol": "tcp",
                    "FromPort": port,
                    "ToPort": port,
                    "UserIdGroupPairs": [{"GroupId": probe}],
                }
                for port in (80, 8081)
            ],
        )
        lb = self.elb.create_load_balancer(
            Name=CLUSTER,
            Subnets=self.subnets,
            Scheme="internal",
            Type="application",
            SecurityGroups=[ingress],
        )["LoadBalancers"][0]
        self.arn = lb["LoadBalancerArn"]
        self.listeners = [
            self.elb.create_listener(
                LoadBalancerArn=self.arn,
                Protocol="HTTP",
                Port=port,
                DefaultActions=[
                    {
                        "Type": "fixed-response",
                        "FixedResponseConfig": {"StatusCode": "404"},
                    }
                ],
            )["Listeners"][0]["ListenerArn"]
            for port in (80, 8081)
        ]
        rules = ec2.describe_security_groups(GroupIds=[ingress])["SecurityGroups"][0][
            "IpPermissions"
        ]
        assert lb["Scheme"] == "internal" and lb["SecurityGroups"] == [ingress]
        assert len(rules) == 2 and {r["FromPort"] for r in rules} == {80, 8081}
        for rule in rules:
            assert rule["IpProtocol"] == "tcp" and rule["FromPort"] == rule["ToPort"]
            assert not any(
                rule.get(k) for k in ("IpRanges", "Ipv6Ranges", "PrefixListIds")
            )
            assert [p["GroupId"] for p in rule["UserIdGroupPairs"]] == [probe]
        self.probe = probe

    def routes(self, name, priority, paired):
        groups, rules = [], []
        for side, listener in zip(("blue", "green"), self.listeners):
            group = self.elb.create_target_group(
                Name=f"{name}-{side}",
                Protocol="HTTP",
                Port=8080,
                VpcId=self.vpc,
                TargetType="ip",
                HealthCheckPath="/healthz",
            )["TargetGroups"][0]["TargetGroupArn"]
            rule = self.elb.create_rule(
                ListenerArn=listener,
                Priority=priority,
                Conditions=[{"Field": "path-pattern", "Values": [f"/{name}/*"]}],
                Actions=[{"Type": "forward", "TargetGroupArn": group}],
            )["Rules"][0]["RuleArn"]
            groups.append(group)
            rules.append(rule)
            if not paired:
                break

        observed = self.elb.describe_target_groups(TargetGroupArns=groups)[
            "TargetGroups"
        ]
        assert {g["TargetGroupArn"] for g in observed} == set(groups)
        assert all(
            g["TargetType"] == "ip" and g["LoadBalancerArns"] == [self.arn]
            for g in observed
        )
        binding = {
            "targetGroupArn": groups[0],
            "containerName": "main",
            "containerPort": 8080,
        }
        if paired:
            binding["advancedConfiguration"] = {
                "alternateTargetGroupArn": groups[1],
                "productionListenerRule": rules[0],
                "testListenerRule": rules[1],
                "roleArn": self.role,
            }
        return binding, rules

    def weights(self, rule):
        (row,) = self.elb.describe_rules(RuleArns=[rule])["Rules"]
        assert row["RuleArn"] == rule
        (action,) = row["Actions"]
        assert action["Type"] == "forward"
        return {
            g["TargetGroupArn"]: g["Weight"]
            for g in action["ForwardConfig"]["TargetGroups"]
        }
