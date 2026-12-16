"""Provision the demo on one EC2 instance in ap-south-1 (Mumbai) with boto3.

    pip install boto3
    python infra/deploy_ec2.py --admin-token <random-secret>

Optional Databricks sync: set DATABRICKS_HOST, DATABRICKS_TOKEN and DATABRICKS_WAREHOUSE_ID
in the environment first (the token is read from the environment, never from the command line).

Creates (idempotently): a security group allowing HTTP 80 only, an Elastic IP (stable URL),
and a t3.medium Ubuntu 24.04 instance whose user-data installs Docker and runs docker compose.
No SSH key and no inbound admin port: the instance pulls new commits itself.
Production version of this would be Terraform/CDK + ECS Fargate + RDS/Aurora.
"""
import argparse
import os
from pathlib import Path

import boto3

REGION = "ap-south-1"
NAME = "adverse-event-lakehouse-demo"
SG_NAME = "aelake-demo-web"
AMI_PARAM = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--admin-token", required=True)
    ap.add_argument("--repo-url", default="https://github.com/sugalivijaychari/adverse-event-lakehouse.git")
    ap.add_argument("--branch", default="develop")
    ap.add_argument("--instance-type", default="t3.medium")
    args = ap.parse_args()

    ec2 = boto3.client("ec2", region_name=REGION)
    ssm = boto3.client("ssm", region_name=REGION)

    vpc_id = ec2.describe_vpcs(Filters=[{"Name": "isDefault", "Values": ["true"]}])["Vpcs"][0]["VpcId"]
    sgs = ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": [SG_NAME]}])["SecurityGroups"]
    if sgs:
        sg_id = sgs[0]["GroupId"]
    else:
        sg_id = ec2.create_security_group(
            GroupName=SG_NAME, Description="Adverse event lakehouse demo: HTTP only", VpcId=vpc_id,
            TagSpecifications=[{"ResourceType": "security-group", "Tags": [{"Key": "Name", "Value": SG_NAME}]}],
        )["GroupId"]
        ec2.authorize_security_group_ingress(GroupId=sg_id, IpPermissions=[{
            "IpProtocol": "tcp", "FromPort": 80, "ToPort": 80,
            "IpRanges": [{"CidrIp": "0.0.0.0/0", "Description": "public demo UI"}]}])

    user_data = (Path(__file__).with_name("ec2-user-data.sh").read_text()
                 .replace("__ADMIN_TOKEN__", args.admin_token)
                 .replace("__REPO_URL__", args.repo_url)
                 .replace("__BRANCH__", args.branch)
                 .replace("__DATABRICKS_HOST__", os.getenv("DATABRICKS_HOST", ""))
                 .replace("__DATABRICKS_TOKEN__", os.getenv("DATABRICKS_TOKEN", ""))
                 .replace("__DATABRICKS_WAREHOUSE_ID__", os.getenv("DATABRICKS_WAREHOUSE_ID", "")))
    ami = ssm.get_parameter(Name=AMI_PARAM)["Parameter"]["Value"]
    inst = ec2.run_instances(
        ImageId=ami, InstanceType=args.instance_type, MinCount=1, MaxCount=1,
        SecurityGroupIds=[sg_id], UserData=user_data,
        MetadataOptions={"HttpTokens": "required", "HttpEndpoint": "enabled"},  # IMDSv2 only
        BlockDeviceMappings=[{"DeviceName": "/dev/sda1",
                              "Ebs": {"VolumeSize": 20, "VolumeType": "gp3", "Encrypted": True}}],
        TagSpecifications=[{"ResourceType": "instance",
                            "Tags": [{"Key": "Name", "Value": NAME}, {"Key": "Project", "Value": "aelake"}]}],
    )["Instances"][0]
    iid = inst["InstanceId"]
    ec2.get_waiter("instance_running").wait(InstanceIds=[iid])

    # Stable public address: reuse the project's Elastic IP (moves it from any older instance).
    eips = ec2.describe_addresses(Filters=[{"Name": "tag:Project", "Values": ["aelake"]}])["Addresses"]
    if eips:
        alloc = eips[0]["AllocationId"]
    else:
        alloc = ec2.allocate_address(Domain="vpc", TagSpecifications=[{
            "ResourceType": "elastic-ip",
            "Tags": [{"Key": "Name", "Value": NAME}, {"Key": "Project", "Value": "aelake"}]}])["AllocationId"]
    ec2.associate_address(AllocationId=alloc, InstanceId=iid, AllowReassociation=True)
    ip = ec2.describe_addresses(AllocationIds=[alloc])["Addresses"][0]["PublicIp"]
    print(f"instance {iid} running; app will be at http://{ip}/ in ~5 minutes")


if __name__ == "__main__":
    main()
