"""Provider contract tests. Run via make test-aws-contracts in a disposable container."""

import os
import secrets
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import boto3
import botocore
from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError
from botocore.stub import Stubber
from developer_platform.runtime.aws import Failure, ObservationError, describe_service
from emulator import ENDPOINT, REGION, STATE, VERSION, client, running

CLUSTER = "contract"
SERVICE = "orders-api"
PREFIX = f"arn:aws:ecs:{REGION}:000000000000:"
TASK = PREFIX + "task-definition/contract:1"
IMAGE = "example.invalid/orders@sha256:" + "a" * 64
PARAMS = {"cluster": CLUSTER, "services": [SERVICE]}
ROW = {
    "clusterArn": PREFIX + "cluster/contract",
    "serviceArn": PREFIX + "service/contract/orders-api",
    "serviceName": SERVICE,
    "desiredCount": 2,
    "runningCount": 1,
    "taskDefinition": TASK,
}


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.ecs = client("ecs")

    def test_valid_observation(self):
        with Stubber(self.ecs) as stub:
            stub.add_response("describe_services", {"services": [ROW]}, PARAMS)
            result = describe_service(self.ecs, CLUSTER, SERVICE)
            self.assertEqual(
                (result.task_definition, result.desired, result.running), (TASK, 2, 1)
            )

    def check_failure(self, expected):
        with self.assertRaises(ObservationError) as error:
            describe_service(self.ecs, CLUSTER, SERVICE)
        self.assertEqual(error.exception.reason, expected)

    def test_client_errors(self):
        with Stubber(self.ecs) as stub:
            for code, status, reason in [
                ("AccessDeniedException", 403, Failure.DENIED),
                ("ClusterNotFoundException", 400, Failure.MISSING),
                ("NotImplemented", 501, Failure.UNSUPPORTED),
                ("ServerException", 500, Failure.UNAVAILABLE),
            ]:
                stub.add_client_error(
                    "describe_services",
                    code,
                    http_status_code=status,
                    expected_params=PARAMS,
                )
                self.check_failure(reason)
            stub.assert_no_pending_responses()

    def test_incomplete_or_wrong_service(self):
        with Stubber(self.ecs) as stub:
            for row in (
                {},
                {**ROW, "serviceName": "payments"},
                {**ROW, "desiredCount": -1},
            ):
                stub.add_response("describe_services", {"services": [row]}, PARAMS)
                self.check_failure(Failure.INVALID)
            stub.add_response(
                "describe_services", {"failures": [{"reason": "MISSING"}]}, PARAMS
            )
            self.check_failure(Failure.MISSING)

    def test_timeout_does_not_retry(self):
        with patch.object(
            self.ecs._endpoint.http_session,
            "send",
            side_effect=ReadTimeoutError(endpoint_url=ENDPOINT),
        ) as send:
            self.check_failure(Failure.TIMEOUT)
            send.assert_called_once()

    def test_ambient_endpoint_and_credentials_ignored(self):
        with patch.dict(
            os.environ,
            {
                "AWS_ENDPOINT_URL": "https://example.invalid",
                "AWS_ENDPOINT_URL_STS": "https://example.invalid",
                "AWS_ACCESS_KEY_ID": secrets.token_hex(10),
                "AWS_SECRET_ACCESS_KEY": secrets.token_hex(20),
                "HTTPS_PROXY": "http://example.invalid",
            },
        ):
            sts = client("sts")
            self.assertEqual(sts.meta.endpoint_url, ENDPOINT)
            self.assertEqual(sts.get_caller_identity()["Account"], "000000000000")

    def test_missing_trust_material_fails_closed(self):
        for name in ("ca.pem", "emulator_credentials"):
            original = STATE / name
            moved = original.with_suffix(".disabled")
            original.rename(moved)
            try:
                with self.assertRaises(FileNotFoundError):
                    client("sts")
            finally:
                moved.rename(original)


class Provider(unittest.TestCase):
    def test_ecs_control_plane(self):
        ec2 = client("ec2")
        vpc = ec2.create_vpc(CidrBlock="10.77.0.0/16")["Vpc"]
        subnet = ec2.create_subnet(VpcId=vpc["VpcId"], CidrBlock="10.77.0.0/24")[
            "Subnet"
        ]["SubnetId"]
        ecs = client("ecs")
        ecs.create_cluster(clusterName=CLUSTER)
        with self.assertRaises(ObservationError) as error:
            describe_service(ecs, CLUSTER, SERVICE)
        self.assertEqual(error.exception.reason, Failure.MISSING)
        task = ecs.register_task_definition(
            family=CLUSTER,
            networkMode="awsvpc",
            requiresCompatibilities=["FARGATE"],
            cpu="256",
            memory="512",
            containerDefinitions=[{"name": "main", "image": IMAGE, "essential": True}],
        )["taskDefinition"]
        self.assertEqual(task["taskDefinitionArn"], TASK)
        registered = ecs.describe_task_definition(taskDefinition=TASK)["taskDefinition"]
        self.assertEqual(registered["containerDefinitions"][0]["image"], IMAGE)
        ecs.create_service(
            cluster=CLUSTER,
            serviceName=SERVICE,
            taskDefinition=TASK,
            desiredCount=0,
            launchType="FARGATE",
            networkConfiguration={"awsvpcConfiguration": {"subnets": [subnet]}},
        )
        ecs.update_service(cluster=CLUSTER, service=SERVICE, desiredCount=0)
        result = describe_service(ecs, CLUSTER, SERVICE)
        self.assertEqual(
            (result.desired, result.running, result.task_definition), (0, 0, TASK)
        )
        deployments = ecs.list_service_deployments(cluster=CLUSTER, service=SERVICE)[
            "serviceDeployments"
        ]
        self.assertTrue(deployments)
        self.assertEqual(deployments[0]["serviceArn"], result.arn)

    def test_registry_and_secrets(self):
        ecr = client("ecr")
        with self.assertRaises(ecr.exceptions.RepositoryNotFoundException):
            ecr.describe_images(repositoryName="probe")
        ecr.create_repository(repositoryName="probe")
        self.assertEqual(
            ecr.describe_images(repositoryName="probe")["imageDetails"], []
        )
        sm = client("secretsmanager")
        name = "probe"
        with self.assertRaises(sm.exceptions.ResourceNotFoundException):
            sm.describe_secret(SecretId=name)
        version = sm.create_secret(Name=name, SecretString=secrets.token_hex(16))[
            "VersionId"
        ]
        observed = sm.describe_secret(SecretId=name)
        self.assertEqual(observed["VersionIdsToStages"][version], ["AWSCURRENT"])
        self.assertNotIn("SecretString", observed)

    def test_load_balancer_build_and_metrics(self):
        elb = client("elbv2")
        with self.assertRaises(ClientError) as error:
            elb.describe_target_health(
                TargetGroupArn="arn:aws:elasticloadbalancing:us-east-1:000000000000:targetgroup/test/0123456789abcdef"
            )
        self.assertEqual(
            error.exception.response["Error"]["Code"], "TargetGroupNotFound"
        )
        missing = "example:11111111-2222-3333-4444-555555555555"
        builds = client("codebuild").batch_get_builds(ids=[missing])
        self.assertEqual(builds["buildsNotFound"], [missing])
        end = datetime.now(UTC)
        metrics = client("cloudwatch").get_metric_statistics(
            Namespace="AWS/ApplicationELB",
            MetricName="RequestCount",
            StartTime=end - timedelta(minutes=10),
            EndTime=end,
            Period=60,
            Statistics=["Sum"],
        )
        self.assertEqual(metrics["Datapoints"], [])


def main():
    print(
        "AWS Emulator",
        VERSION,
        "boto3",
        boto3.__version__,
        "botocore",
        botocore.__version__,
    )
    with running():
        suite = unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        sts = client("sts")
        attempts = []
        sts.meta.events.register(
            "before-send.sts.GetCallerIdentity",
            lambda request, **kw: attempts.append(request.url),
        )
    # Use the SAME signed client after the process is gone. No alternate endpoint.
    try:
        sts.get_caller_identity()
    except EndpointConnectionError:
        if attempts != [ENDPOINT + "/"]:
            raise AssertionError("Expected exactly one loopback attempt")
        print("Disconnected emulator · one loopback attempt, no fallback")
    else:
        raise AssertionError("Expected connection failure after shutdown")
    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
