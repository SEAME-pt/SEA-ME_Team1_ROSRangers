from setuptools import find_packages, setup

package_name = "perception_node"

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
    description="Perception skeleton: which detections may give a target",
    license="MIT",
    tests_require=["pytest"],
)
