"""M3.04 emulator infrastructure. Extend the M3.01 cluster and deployment boundary."""

import json
import re
from datetime import UTC, datetime

from template import GROUP, ROLES, STACK, render, settings

ZONE = "pilot.internal"
HOST = "platform." + ZONE
PORTS = {"Portal": 3000, "Api": 8000}
SUBNETS = ["SubnetA", "SubnetB"]


def ref(name):
    return {"Ref": name}


def resource(kind, **properties):
    return {"Type": "AWS::" + kind, "Properties": properties}


def pilot(cfg, now):
    if (cfg["account"], cfg["region"], cfg["budget_usd"]) != (
        "000000000000",
        "us-east-1",
        0,
    ):
        raise ValueError("Only the local zero-budget pilot fixture is supported")
    template = render(cfg, now)
    r = template["Resources"]
    tags = r["Logs"]["Properties"]["Tags"]
    network(r, cfg, tags)
    ingress(r, cfg, tags)
    delivery(r, cfg, tags)
    return template


def network(r, cfg, tags):
    vpc = ref("Vpc")
    subnets = [ref(name) for name in SUBNETS]
    r["Vpc"] = resource(
        "EC2::VPC",
        CidrBlock="10.42.0.0/16",
        EnableDnsSupport=True,
        EnableDnsHostnames=True,
        Tags=tags,
    )
    for index, name in enumerate(SUBNETS):
        r[name] = resource(
            "EC2::Subnet",
            VpcId=vpc,
            AvailabilityZone=cfg["region"] + "ab"[index],
            CidrBlock=f"10.42.{index}.0/24",
            MapPublicIpOnLaunch=False,
            Tags=tags,
        )

    def group(name, sources=()):
        r[name] = resource(
            "EC2::SecurityGroup",
            VpcId=vpc,
            GroupDescription=name,
            Tags=tags,
            SecurityGroupIngress=[
                {
                    "IpProtocol": "tcp",
                    "FromPort": port,
                    "ToPort": port,
                    "SourceSecurityGroupId": ref(source),
                }
                for source, port in sources
            ],
        )

    group("Clients")
    group("Ingress", [("Clients", 80)])
    group("PortalNet", [("Ingress", PORTS["Portal"])])
    group("ApiNet", [("Ingress", PORTS["Api"])])
    group("WorkerNet")
    group("DatabaseNet", [("ApiNet", 5432), ("WorkerNet", 5432)])
    group("Endpoints", [(name + "Net", 443) for name in ROLES])
    for name in ("ecr.api", "ecr.dkr", "logs", "secretsmanager", "ecs"):
        r[name.replace(".", "") + "Endpoint"] = resource(
            "EC2::VPCEndpoint",
            VpcEndpointType="Interface",
            VpcId=vpc,
            ServiceName=f"com.amazonaws.{cfg['region']}.{name}",
            PrivateDnsEnabled=True,
            SubnetIds=subnets,
            SecurityGroupIds=[ref("Endpoints")],
            Tags=tags,
        )
    r["PrivateRoutes"] = resource("EC2::RouteTable", VpcId=vpc, Tags=tags)
    for name in SUBNETS:
        r[name + "Routes"] = resource(
            "EC2::SubnetRouteTableAssociation",
            SubnetId=ref(name),
            RouteTableId=ref("PrivateRoutes"),
        )
    r["LayerStorage"] = resource(
        "EC2::VPCEndpoint",
        VpcEndpointType="Gateway",
        VpcId=vpc,
        ServiceName=f"com.amazonaws.{cfg['region']}.s3",
        RouteTableIds=[ref("PrivateRoutes")],
        Tags=tags,
    )


def ingress(r, cfg, tags):
    vpc = ref("Vpc")
    subnets = [ref(name) for name in SUBNETS]
    r["IngressAlb"] = resource(
        "ElasticLoadBalancingV2::LoadBalancer",
        Name=STACK,
        Scheme="internal",
        Type="application",
        Subnets=subnets,
        SecurityGroups=[ref("Ingress")],
        Tags=tags,
    )
    r["Listener"] = resource(
        "ElasticLoadBalancingV2::Listener",
        LoadBalancerArn=ref("IngressAlb"),
        Port=80,
        Protocol="HTTP",
        DefaultActions=[
            {"Type": "fixed-response", "FixedResponseConfig": {"StatusCode": "404"}}
        ],
    )
    for priority, (name, port) in enumerate(PORTS.items(), 1):
        target = name + "Target"
        r[target] = resource(
            "ElasticLoadBalancingV2::TargetGroup",
            Name=STACK + "-" + name.lower(),
            Port=port,
            Protocol="HTTP",
            VpcId=vpc,
            TargetType="ip",
            HealthCheckPath="/" if name == "Portal" else "/healthz",
            Tags=tags,
        )
        paths = ["/", "/_next/*"] if name == "Portal" else ["/api/v1/*"]
        rule = resource(
            "ElasticLoadBalancingV2::ListenerRule",
            ListenerArn=ref("Listener"),
            Priority=priority,
            Conditions=[
                {"Field": "host-header", "Values": [HOST]},
                {"Field": "path-pattern", "Values": paths},
            ],
            Actions=[{"Type": "forward", "TargetGroupArn": ref(target)}],
        )
        r[name + "Route"] = rule
    r["Zone"] = resource(
        "Route53::HostedZone",
        Name=ZONE,
        VPCs=[{"VPCId": vpc, "VPCRegion": cfg["region"]}],
        HostedZoneTags=tags,
    )


def delivery(r, cfg, tags):
    r["AppCredential"] = resource(
        "SecretsManager::Secret",
        Name=STACK + "/application",
        GenerateSecretString={"PasswordLength": 40, "ExcludePunctuation": True},
        Tags=tags,
    )
    for name in ("Portal", "Backend", "App"):
        r[name + "Repo"] = resource(
            "ECR::Repository",
            RepositoryName=STACK + "/" + name.lower(),
            ImageTagMutability="IMMUTABLE",
            ImageScanningConfiguration={"ScanOnPush": True},
            Tags=tags,
        )
    prefix = f"{cfg['region']}:{cfg['account']}"

    def allow(actions, scope):
        return {"Effect": "Allow", "Action": actions, "Resource": scope}

    def role(name, trust, statements):
        r[name] = resource(
            "IAM::Role",
            RoleName=STACK + "-" + name.lower(),
            Tags=tags,
            AssumeRolePolicyDocument=trust,
            Policies=[
                {
                    "PolicyName": "PilotScope",
                    "PolicyDocument": {
                        "Version": "2012-10-17",
                        "Statement": statements,
                    },
                }
            ],
        )

    logs = allow(
        ["logs:CreateLogStream", "logs:PutLogEvents"],
        f"arn:aws:logs:{prefix}:log-group:{GROUP}:*",
    )
    auth = allow("ecr:GetAuthorizationToken", "*")
    repo = f"arn:aws:ecr:{prefix}:repository/{STACK}/"
    for name in ("Portal", "Backend"):
        rules = [
            logs,
            auth,
            allow(
                [
                    "ecr:BatchCheckLayerAvailability",
                    "ecr:GetDownloadUrlForLayer",
                    "ecr:BatchGetImage",
                ],
                repo + name.lower(),
            ),
        ]
        if name == "Backend":
            rules.append(
                allow(
                    "secretsmanager:GetSecretValue",
                    ref("AppCredential"),
                )
            )
        role(
            name + "Execution",
            r["Api"]["Properties"]["AssumeRolePolicyDocument"],
            rules,
        )
    role(
        "Build",
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "sts:AssumeRole",
                    "Principal": {"Service": "codebuild.amazonaws.com"},
                    "Condition": {
                        "StringEquals": {
                            "aws:SourceAccount": cfg["account"],
                            "aws:SourceArn": f"arn:aws:codebuild:{prefix}:project/{STACK}",
                        }
                    },
                }
            ],
        },
        [
            logs,
            auth,
            allow(
                [
                    "ecr:BatchCheckLayerAvailability",
                    "ecr:InitiateLayerUpload",
                    "ecr:UploadLayerPart",
                    "ecr:CompleteLayerUpload",
                    "ecr:PutImage",
                ],
                repo + "app",
            ),
        ],
    )
    # No repository connection or build execution until M3.06–07.
    r["Project"] = resource(
        "CodeBuild::Project",
        Name=STACK,
        Tags=tags,
        ServiceRole={"Fn::GetAtt": ["Build", "Arn"]},
        TimeoutInMinutes=5,
        ConcurrentBuildLimit=1,
        Source={
            "Type": "NO_SOURCE",
            "BuildSpec": "version: 0.2\nphases:\n  build:\n    commands: ['exit 1']",
        },
        Artifacts={"Type": "NO_ARTIFACTS"},
        Environment={
            "Type": "LINUX_CONTAINER",
            "ComputeType": "BUILD_GENERAL1_SMALL",
            "Image": "aws/codebuild/standard:7.0",
            "PrivilegedMode": False,
        },
        LogsConfig={"CloudWatchLogs": {"Status": "ENABLED", "GroupName": ref("Logs")}},
    )
    r["UnhealthyApi"] = resource(
        "CloudWatch::Alarm",
        AlarmName=STACK + "-unhealthy-api",
        Namespace="AWS/ApplicationELB",
        MetricName="UnHealthyHostCount",
        Statistic="Maximum",
        Dimensions=[
            {
                "Name": "TargetGroup",
                "Value": {"Fn::GetAtt": ["ApiTarget", "TargetGroupFullName"]},
            },
            {
                "Name": "LoadBalancer",
                "Value": {"Fn::GetAtt": ["IngressAlb", "LoadBalancerFullName"]},
            },
        ],
        ComparisonOperator="GreaterThanThreshold",
        Threshold=0,
        Period=60,
        EvaluationPeriods=2,
        TreatMissingData="breaching",
        Tags=tags,
    )


# Fixture digests describe only task configuration. No image is published or pulled.
REGISTRY = f"000000000000.dkr.ecr.us-east-1.amazonaws.com/{STACK}/"
IMAGES = {
    name: REGISTRY + name + "@sha256:" + marker * 64
    for name, marker in (("portal", "a"), ("backend", "b"))
}
DB_HOST = "db." + ZONE
COMMANDS = {
    "Portal": [
        "node",
        "node_modules/next/dist/bin/next",
        "start",
        "--hostname",
        "0.0.0.0",
    ],
    "Api": [
        "uvicorn",
        "developer_platform.pilot:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
    ],
    "Worker": ["python", "-m", "developer_platform.pilot"],
}


def workloads(ids, version, images):
    """Only exact, digest-pinned ECR paths and fixed pilot entry points are permitted."""
    if set(images) != set(IMAGES) or any(
        not re.fullmatch(re.escape(REGISTRY + repo) + r"@sha256:[0-9a-f]{64}", image)
        for repo, image in images.items()
    ):
        raise ValueError("Expected a pinned pilot ECR image per repository")
    if not re.fullmatch("[A-Za-z0-9-]{32,64}", version):
        raise ValueError("Expected one pinned secret version")
    resources = {}

    def role(name):
        return "arn:aws:iam::000000000000:role/" + ids[name]

    for name in ROLES:
        kind = "Portal" if name == "Portal" else "Backend"
        env = {"PLATFORM_MODE": "pilot"}
        container = {
            "Name": name,
            "Essential": True,
            "Image": images[kind.lower()],
            "Command": COMMANDS[name],
            "LogConfiguration": {
                "LogDriver": "awslogs",
                "Options": {
                    "awslogs-group": GROUP,
                    "awslogs-region": "us-east-1",
                    "awslogs-stream-prefix": name.lower(),
                },
            },
        }
        if kind == "Backend":
            env["DATABASE_URL"] = (
                f"postgresql+psycopg://platform_app@{DB_HOST}/platform?sslmode=require"
            )
            container["Secrets"] = [
                {
                    "Name": "PGPASSWORD",
                    "ValueFrom": ids["AppCredential"] + ":::" + version,
                }
            ]
        container["Environment"] = [{"Name": k, "Value": v} for k, v in env.items()]
        task = name + "Task"
        service = resource(
            "ECS::Service",
            Cluster=ids["Cluster"],
            ServiceName=name.lower(),
            LaunchType="FARGATE",
            DesiredCount=1,
            TaskDefinition=ref(task),
            NetworkConfiguration={
                "AwsvpcConfiguration": {
                    "AssignPublicIp": "DISABLED",
                    "SecurityGroups": [ids[name + "Net"]],
                    "Subnets": [ids[s] for s in SUBNETS],
                }
            },
        )
        if name in PORTS:
            container["PortMappings"] = [{"ContainerPort": PORTS[name]}]
            service["Properties"]["LoadBalancers"] = [
                {
                    "ContainerName": name,
                    "ContainerPort": PORTS[name],
                    "TargetGroupArn": ids[name + "Target"],
                }
            ]
        resources[task] = resource(
            "ECS::TaskDefinition",
            Family=STACK + "-" + name.lower(),
            RequiresCompatibilities=["FARGATE"],
            NetworkMode="awsvpc",
            Cpu="256",
            Memory="512",
            TaskRoleArn=role(name),
            ExecutionRoleArn=role(kind + "Execution"),
            ContainerDefinitions=[container],
        )
        resources[name + "Service"] = service
    return {"AWSTemplateFormatVersion": "2010-09-09", "Resources": resources}


if __name__ == "__main__":
    print(json.dumps(pilot(settings(), datetime.now(UTC)), indent=2))
