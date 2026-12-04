"""Failover decisions and actions shared by the standby watchdog and the Lambda backup path."""
import os
import time
from pathlib import Path
from typing import Callable

from botocore.exceptions import ClientError

# Error codes meaning "the volume is no longer active in source_az" (set from preflight results).
ALREADY_CODES = ("IncorrectState",)  # preflight2: second call → IncorrectState "no ... volumes ... active in <az>"


def should_fail_over(primary_fails: int, witness_says_down: bool, threshold: int = 3) -> bool:
    return primary_fails >= threshold and witness_says_down


def _active_azs(ec2, instance_id: str) -> set[str]:
    vs = ec2.describe_volumes(Filters=[{"Name": "attachment.instance-id", "Values": [instance_id]}])["Volumes"]
    return {v["AvailabilityZone"] for v in vs if v.get("MultiAvailabilityZoneConfiguration")}


def maz_failover(ec2, instance_id: str, source_az: str, retry_s: int = 60,
                 sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.monotonic) -> str:
    # source_az comes from static config: passing a freshly read AZ would flip the volume back.
    if source_az not in _active_azs(ec2, instance_id):
        return "already"
    end = now() + retry_s
    while True:
        try:
            ec2.failover_volumes(InstanceId=instance_id, SourceActiveAvailabilityZone=source_az)
            return "done"
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code in ALREADY_CODES:
                return "already"
            if code != "FailoverNotReady" or now() >= end:
                if code == "FailoverNotReady":
                    return "not_ready_timeout"
                raise
            sleep(1)


def wait_device_readable(read_fn: Callable[[], bool], timeout_s: float = 30, sleep: Callable[[float], None] = time.sleep) -> float:
    t0 = time.monotonic()
    while not read_fn():
        if time.monotonic() - t0 > timeout_s:
            raise TimeoutError("device still not readable")
        sleep(0.1)
    return time.monotonic() - t0


def run_once(lock: Path, steps: list[tuple[str, Callable[[], object]]], emit) -> bool:
    """Run take-over steps once per host; a concurrent second actor returns False."""
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.close(fd)
    for name, fn in steps:
        fn()
        emit(name)
    return True
