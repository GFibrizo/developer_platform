"""M3.02. Run with make test-aws-strategies in the isolated emulator image."""

import json
import time
import unittest
from datetime import UTC, datetime

import boto3
import botocore
from emulator import REGION, VERSION, client, running
from strategy_fixture import CLUSTER, DIGEST, STAGE, Topology, configuration, task

from developer_platform.delivery.domain import Conflict
from developer_platform.delivery.ecs import (
    Pause,
    Prerequisites,
    SettingsChange,
    validate_ecs_strategy,
)
from developer_platform.runtime.aws import describe_service


class Service:
    """Track exact deployments of one disposable service, independently of list order."""

    def __init__(self, ecs, topology, name, strategy, priority, baseline):
        self.ecs, self.topology = ecs, topology
        self.name, self.strategy = name, strategy
        paired = strategy != "ROLLING"
        self.binding, self.rules = topology.routes(name, priority, paired)
        self.cluster = f"arn:aws:ecs:{REGION}:000000000000:cluster/{CLUSTER}"
        self.arn = f"arn:aws:ecs:{REGION}:000000000000:service/{CLUSTER}/{name}"
        self.seen = set()
        self.report = {"service": self.arn, "deployments": []}
        self.baseline = baseline
        assert name not in [
            a.rsplit("/", 1)[-1]
            for a in ecs.list_services(cluster=CLUSTER)["serviceArns"]
        ]
        ecs.create_service(
            cluster=CLUSTER,
            serviceName=name,
            taskDefinition=baseline,
            # The isolated emulator can stabilize a control-plane deployment at zero.
            # A separate scale-up checks actual task and target observations.
            desiredCount=0,
            launchType="FARGATE",
            deploymentController={"type": "ECS"},
            deploymentConfiguration=configuration(strategy, pause=False),
            networkConfiguration={
                "awsvpcConfiguration": {
                    "subnets": topology.subnets,
                    "assignPublicIp": "DISABLED",
                }
            },
            loadBalancers=[self.binding],
        )
        self.track("create")
        self.wait("SUCCESSFUL")
        self.baseline_revision = self.record["revision"]
        service = describe_service(ecs, CLUSTER, name)
        assert service.arn == self.arn and service.task_definition == baseline
        assert (service.desired, service.running) == (0, 0)
        self.report.update(
            control_desired=service.desired,
            control_running=service.running,
            rules=self.rules,
        )

    def check_readiness(self):
        self.ecs.update_service(cluster=CLUSTER, service=self.name, desiredCount=4)
        service = describe_service(self.ecs, CLUSTER, self.name)
        assert (service.desired, service.running) == (4, 0)
        groups = [self.binding["targetGroupArn"]]
        if "advancedConfiguration" in self.binding:
            groups.append(
                self.binding["advancedConfiguration"]["alternateTargetGroupArn"]
            )
        for group in groups:
            assert (
                self.topology.elb.describe_target_health(TargetGroupArn=group)[
                    "TargetHealthDescriptions"
                ]
                == []
            )
        self.report.update(
            desired=service.desired, running=service.running, registered_targets=0
        )

    def track(self, operation):
        result = self.ecs.list_service_deployments(cluster=CLUSTER, service=self.name)
        assert not result.get("nextToken")
        rows = result["serviceDeployments"]
        assert all(
            d["serviceArn"] == self.arn and d["clusterArn"] == self.cluster
            for d in rows
        )
        (new,) = [d for d in rows if d["serviceDeploymentArn"] not in self.seen]
        self.deployment = new["serviceDeploymentArn"]
        self.seen.add(self.deployment)
        self.record = {
            "operation": operation,
            "arn": self.deployment,
            "revision": new["targetServiceRevisionArn"],
        }
        self.report["deployments"].append(self.record)

    def wait(self, expected, seconds=12):
        end = time.monotonic() + seconds
        while True:
            result = self.ecs.describe_service_deployments(
                serviceDeploymentArns=[self.deployment]
            )
            assert not result.get("failures")
            (d,) = result["serviceDeployments"]
            assert (
                d["serviceDeploymentArn"] == self.deployment
                and d["serviceArn"] == self.arn
            )
            assert d["targetServiceRevision"]["arn"] == self.record["revision"]
            status = d["status"]
            hooks = d.get("lifecycleHookDetails", [])
            if expected == "pause" and any(
                h["status"] == "AWAITING_ACTION" for h in hooks
            ):
                assert status == "IN_PROGRESS" and d["lifecycleStage"] == STAGE
                return d
            if status == expected:
                self.record.update(
                    status=status,
                    hooks=[{"id": h["hookId"], "status": h["status"]} for h in hooks],
                )
                return d
            if time.monotonic() >= end or status in {
                "SUCCESSFUL",
                "STOPPED",
                "ROLLBACK_FAILED",
                "ROLLBACK_SUCCESSFUL",
            }:
                raise AssertionError(
                    f"{self.deployment} expected {expected}, observed {status}, {hooks}"
                )
            time.sleep(0.25)

    def update(self, candidate, operation):
        config = configuration(self.strategy, pause=True)
        self.ecs.update_service(
            cluster=CLUSTER,
            service=self.name,
            taskDefinition=candidate,
            deploymentConfiguration=config,
        )
        self.track(operation)
        result = self.ecs.describe_services(cluster=CLUSTER, services=[self.name])
        assert not result.get("failures")
        (row,) = result["services"]
        assert row["serviceArn"] == self.arn and row["taskDefinition"] == candidate
        assert (
            row["loadBalancers"] == [self.binding]
            and row["deploymentController"]["type"] == "ECS"
        )
        observed = row["deploymentConfiguration"]
        assert all(observed[k] == v for k, v in config.items())
        self.report.update(
            controller=row["deploymentController"]["type"],
            binding=row["loadBalancers"][0],
            configuration={k: observed[k] for k in config},
        )
        if self.strategy == "ROLLING":
            self.wait("SUCCESSFUL")
            return

        d = self.wait("pause")
        (hook,) = d["lifecycleHookDetails"]
        assert hook["targetType"] == "PAUSE" and hook["timeoutAction"] == "ROLLBACK"
        self.expires = hook["expiresAt"]
        assert 0 < (self.expires - datetime.now(UTC)).total_seconds() <= 61
        self.hook = hook["hookId"]
        assert self.hook
        self.record.update(
            stage=d["lifecycleStage"],
            pause_id=self.hook,
            expires=self.expires.isoformat(),
        )
        assert self.topology.weights(self.rules[0]) == {
            self.binding["targetGroupArn"]: 1
        }
        alternate = self.binding["advancedConfiguration"]["alternateTargetGroupArn"]
        assert self.topology.weights(self.rules[1]) == {alternate: 1}
        self.record.update(ordinary_at_pause="blue", test_at_pause="green")

    def decide(self, action):
        assert datetime.now(UTC) < self.expires
        response = self.ecs.continue_service_deployment(
            serviceDeploymentArn=self.deployment,
            hookId=self.hook,
            action=action,
        )
        assert response["serviceDeploymentArn"] == self.deployment

    def verify_restore(self, *, timeout):
        if timeout:
            # Allow the actual emulator deadline to elapse. Never synthesize a timeout.
            time.sleep(max(0, (self.expires - datetime.now(UTC)).total_seconds()))
        d = self.wait("ROLLBACK_SUCCESSFUL")
        (hook,) = self.record["hooks"]
        assert hook == {
            "id": self.hook,
            "status": "TIMED_OUT" if timeout else "SUCCEEDED",
        }
        assert d["rollback"]["serviceRevisionArn"] == self.baseline_revision
        service = describe_service(self.ecs, CLUSTER, self.name)
        assert service.task_definition == self.baseline
        assert self.topology.weights(self.rules[0]) == {
            self.binding["targetGroupArn"]: 1
        }
        self.record.update(
            restored_revision=self.baseline_revision,
            restored_task=service.task_definition,
        )

    def prerequisites(self):
        config = self.report["configuration"]
        canary = config.get("canaryConfiguration")
        paired = "advancedConfiguration" in self.report["binding"]
        return Prerequisites(
            controller=self.report["controller"],
            strategy=config["strategy"],
            replicas=self.report["desired"],
            running=self.report["running"],
            task_limit=8,
            restricted=True,
            paired_routing=paired,
            pauses=(Pause(self.deployment, self.hook, 0),) if paired else (),
            timeout_restores=self.record["operation"] == "timeout"
            and "restored_revision" in self.record,
            canary=(canary["canaryPercent"], canary["canaryBakeTimeInMinutes"])
            if canary
            else None,
            rolling=(config["minimumHealthyPercent"], config["maximumPercent"])
            if not paired
            else None,
        )


class StrategyProbe(unittest.TestCase):
    def test_emulated_prerequisites(self):
        with running():
            ecs = client("ecs")
            topology = Topology()
            ecs.create_cluster(clusterName=CLUSTER)
            previous, candidate = (
                task(ecs, marker) for marker in ("prod-13", "prod-14")
            )
            snapshots = []
            for arn in (previous, candidate):
                definition = ecs.describe_task_definition(taskDefinition=arn)[
                    "taskDefinition"
                ]
                (container,) = definition["containerDefinitions"]
                self.assertEqual(container["image"], f"example.invalid/app@{DIGEST}")
                snapshots.append(container["environment"][0]["value"])
            self.assertEqual(snapshots, ["prod-13", "prod-14"])
            change = SettingsChange(DIGEST, DIGEST, *snapshots)

            blue = Service(ecs, topology, "blue-green", "BLUE_GREEN", 1, previous)
            blue.update(candidate, "timeout")
            canary = Service(ecs, topology, "canary", "CANARY", 2, previous)
            canary.update(candidate, "reject")
            canary.decide("ROLLBACK")
            canary.verify_restore(timeout=False)
            canary.update(candidate, "continue")
            canary.decide("CONTINUE")
            d = canary.wait("SUCCESSFUL")
            # Pin this gap. Review eligibility if the emulator starts pausing at 5%.
            self.assertEqual(
                canary.record["hooks"], [{"id": canary.hook, "status": "SUCCEEDED"}]
            )
            canary.record["requested_final_percent"] = d["targetServiceRevision"][
                "requestedProductionTrafficWeight"
            ]
            self.assertEqual(canary.record["requested_final_percent"], 100)
            canary.record["ordinary_after"] = topology.weights(canary.rules[0])
            self.assertEqual(
                canary.record["ordinary_after"], {canary.binding["targetGroupArn"]: 1}
            )

            rolling = Service(ecs, topology, "rolling", "ROLLING", 3, previous)
            rolling.update(candidate, "replace")
            blue.verify_restore(timeout=True)

            for service in (blue, canary, rolling):
                service.check_readiness()

            blocked = {}
            for method, service in (
                ("initial", rolling),
                ("blue-green", blue),
                ("canary", canary),
                ("canary-safe", canary),
                ("rolling", rolling),
            ):
                for settings in (
                    [None, change]
                    if method in {"blue-green", "canary", "rolling"}
                    else [None]
                ):
                    with self.assertRaises(Conflict) as error:
                        validate_ecs_strategy(
                            method, service.prerequisites(), settings=settings
                        )
                    blocked[method + ("-settings" if settings else "")] = str(
                        error.exception
                    )

            self.assertIn("distinct pause", blocked["canary"])
            self.assertIn("p95", blocked["canary-safe"])
            self.assertIn("healthy baseline", blocked["blue-green"])
            self.assertIn("healthy baseline", blocked["rolling"])
            self.assertIn("empty", blocked["initial"])
            print(
                json.dumps(
                    {
                        "emulator": VERSION,
                        "boto3": boto3.__version__,
                        "botocore": botocore.__version__,
                        "region": REGION,
                        "alb": topology.arn,
                        "restricted_to": topology.probe,
                        "digest": DIGEST,
                        "settings": snapshots,
                        "tasks": [previous, candidate],
                        "services": [s.report for s in (blue, canary, rolling)],
                        "blocked": blocked,
                    },
                    indent=2,
                )
            )
