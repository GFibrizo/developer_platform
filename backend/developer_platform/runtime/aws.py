"""Read-only ECS adapter. The composition root supplies a configured SDK client."""

from dataclasses import dataclass
from enum import StrEnum

from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    HTTPClientError,
    ReadTimeoutError,
)


class Failure(StrEnum):
    DENIED = "denied"
    MISSING = "missing"
    TIMEOUT = "timeout"
    UNSUPPORTED = "unsupported"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"


class ObservationError(Exception):
    def __init__(self, reason: Failure):
        self.reason = reason
        super().__init__(f"Cannot observe ECS service ({reason.value})")


@dataclass(frozen=True)
class ServiceObservation:
    arn: str
    task_definition: str
    desired: int
    running: int


def describe_service(ecs, cluster: str, service: str) -> ServiceObservation:
    """Read exactly one named service. Missing evidence never implies zero tasks."""
    try:
        result = ecs.describe_services(cluster=cluster, services=[service])
    except (ConnectTimeoutError, ReadTimeoutError) as exc:
        raise ObservationError(Failure.TIMEOUT) from exc
    except (EndpointConnectionError, HTTPClientError) as exc:
        raise ObservationError(Failure.UNAVAILABLE) from exc
    except ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        code = exc.response["Error"]["Code"]
        if status == 501:
            reason = Failure.UNSUPPORTED
        elif status == 403 or code in {"AccessDenied", "AccessDeniedException"}:
            reason = Failure.DENIED
        elif code in {"ClusterNotFoundException", "ServiceNotFoundException"}:
            reason = Failure.MISSING
        else:
            reason = Failure.UNAVAILABLE
        raise ObservationError(reason) from exc

    # ECS can also return a failures list with a successful HTTP status.
    failures = result.get("failures", [])
    rows = result.get("services", [])
    if not rows and len(failures) == 1 and failures[0].get("reason") == "MISSING":
        raise ObservationError(Failure.MISSING)
    if failures or len(rows) != 1:
        raise ObservationError(Failure.INVALID)
    row = rows[0]
    if (
        row.get("serviceName") != service
        or not row.get("clusterArn", "").endswith(":cluster/" + cluster)
        or not row.get("serviceArn", "").endswith(":service/" + cluster + "/" + service)
        or not row.get("taskDefinition")
        or any(
            type(row.get(k)) is not int or row[k] < 0
            for k in ("desiredCount", "runningCount")
        )
    ):
        raise ObservationError(Failure.INVALID)
    return ServiceObservation(
        row["serviceArn"],
        row["taskDefinition"],
        row["desiredCount"],
        row["runningCount"],
    )
