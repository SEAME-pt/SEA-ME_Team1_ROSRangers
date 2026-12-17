"""Each test file has its own ROS domain (ADR-025 E5, test block 60-101 in E1.4).

ground-ros2 runs several test files at once (pytest-xdist): two files on one
domain would hear each other's topics, and fail only now and then.
No ROS needed.
"""

import re
from pathlib import Path

DRONE = Path(__file__).resolve().parents[2]
SMOKE_TEST = DRONE / "ground/tools/smoke_test.sh"
TEST_BLOCK = range(60, 102)


def starts_ros(text):
    """The test file starts ROS itself, or starts a node as a subprocess."""
    if re.search(r"^\s*rclpy\.init\(", text, re.M):
        return True
    starts_process = re.search(r"subprocess\.(Popen|run|call|check_\w+)\(", text)
    mentions_ros = re.search(r"rclpy|--ros-args|[\"']ros2[\"']", text)
    return bool(starts_process and mentions_ros)


def files_by_domain():
    """{domain: [files that use it]}: the test files and the smoke test.

    Domain None: a file that starts ROS without a `TEST_DOMAIN_ID = <number>` line.
    """
    test_files = [*DRONE.glob("ground/src/**/test_*.py"), *DRONE.glob("tests/**/*.py")]
    found = {}
    for path in [*test_files, SMOKE_TEST]:
        if path == Path(__file__).resolve():
            continue  # names the ROS calls, starts none
        text = path.read_text()
        name = "export ROS_DOMAIN_ID" if path == SMOKE_TEST else "TEST_DOMAIN_ID"
        match = re.search(rf"^{name} ?= ?(\d+)", text, re.M)
        if match:
            domain = int(match.group(1))
        elif path == SMOKE_TEST or starts_ros(text):
            domain = None
        else:
            continue  # no ROS in this file
        found.setdefault(domain, []).append(str(path.relative_to(DRONE)))
    return found


def test_a_node_started_as_a_subprocess_counts_as_ros():
    assert starts_ros('NODE = ["x", "--ros-args"]\nsubprocess.Popen(NODE)\n')
    assert starts_ros('subprocess.run(["ros2", "launch", "x"])\n')
    assert not starts_ros('subprocess.run(["bash", "x.sh"])\n')


def test_no_two_test_files_share_a_domain():
    domains = files_by_domain()
    assert len(domains) > 1, "no TEST_DOMAIN_ID found: did the test files move?"
    assert None not in domains, f"ROS without its own domain: {domains[None]}"
    shared = {domain: files for domain, files in domains.items() if len(files) > 1}
    assert not shared, f"test files sharing a ROS domain: {shared}"


def test_every_domain_is_in_the_test_block():
    outside = {d: f for d, f in files_by_domain().items() if d not in TEST_BLOCK}
    assert not outside, f"domains outside 60-101 (ADR-025 E1.4): {outside}"
