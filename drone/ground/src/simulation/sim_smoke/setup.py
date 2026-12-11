from setuptools import find_packages, setup

package_name = "sim_smoke"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Team 1 ROS Rangers",
    maintainer_email="rosrangers@example.com",
    description="SIMULATION ONLY: make sim-smoke's, sim-hold's, sim-sequence's and sim-record's scenarios and checks",
    license="MIT",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "sim_smoke_scenario = sim_smoke.smoke_scenario:main",
            "sim_hold_scenario = sim_smoke.hold_scenario:main",
            "sim_sequence_scenario = sim_smoke.sequence_scenario:main",
            "sim_record_scenario = sim_smoke.record_scenario:main",
        ],
    },
)
