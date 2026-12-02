"""Source-only SRCE checks against the pinned CloudFormation and Chalice contracts."""

import base64
import json
import os

import pytest

from src.foursight_api_policy import source_cidr_policy
from src.foursight_srce_runtime import CHECK_QUEUE, generated_name_prefix
from src.parts.codebuild import C4CodeBuild
from src.parts.iam import C4IAM
from src.parts.srce_datastore import C4SRCEDatastore
from src.parts.srce_ecs_blue_green import SRCEECSBlueGreen
from src.parts.srce_sentieon import C4SRCESentieonSupport
from .terraform_runner import resources
from .test_foursight_srce_runtime import SCHEDULES, SCOPE, STACK, applied
from .test_terraform_parity import (
    ACCOUNT, CERT, COMPUTE_SUBNETS, DB_SUBNETS, INVENTORY, NETWORK, REGION, ROLE,
    cfn_resources, imports, lower_keys, policy_statements, resolve,
    synthesis_config as parity_synthesis_config, tf as mock_plans,
)

synthesis_config = parity_synthesis_config
tf = mock_plans

pytestmark = pytest.mark.skipif(os.environ.get("TF_PARITY") != "1", reason="Requires mock-provider plans")
PREFIX_LIST = "pl-0123456789abcdef0"
SECRET = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:portal/backend-AbCdEf"
DIGEST = "sha256:" + "3" * 64
SPLUNK_IMAGE = "example.com/observability/fluent-bit@" + DIGEST
GITHUB = f"arn:aws:codebuild:{REGION}:{ACCOUNT}:token/github"


def native(plan, kind):
    return [r["values"] for r in resources(plan, kind)]


@pytest.mark.parametrize("mode", ["closed", "prefix-list", "cidrs", "http-opt-out"])
def test_srce_ecs_stages_and_sidecars(tf, synthesis_config, synthesize, mode):
    closed = mode == "closed"
    canary = mode in ("prefix-list", "cidrs")
    cidrs = ["198.51.100.7/32", "2001:db8::/32"]
    source = {"prefix_list_id": PREFIX_LIST} if mode == "prefix-list" else {"source_cidrs": cidrs}
    ex = imports("smaht", True)
    falcon_arn = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:falcon-cid-AbCdEf"
    splunk_arn = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:splunk-hec-AbCdEf"
    synthesis_config("smaht", "blue/green", {
        "vpc.id": NETWORK["vpc_id"],
        "vpc.cidr": NETWORK["cidr_block"],
        "ecs.lb_certificate_arn": None if closed else CERT,
        "ecs.bootstrap_closed": closed,
        "ecs.staging_canary": canary,
        "ecs.staging_canary_source_prefix_list": PREFIX_LIST if mode == "prefix-list" else None,
        "ecs.staging_canary_source_cidrs": cidrs if mode == "cidrs" else None,
        "ecs.backend_tls": False if mode == "http-opt-out" else None,
        "ecs.backend_tls_secret_arn": SECRET,
        "crowdstrike.cid_secret_arn": falcon_arn,
        "crowdstrike.sensor_image_digest": DIGEST,
        "splunk.enabled": True,
        "splunk.hec_host": "hec.example.com",
        "splunk.hec_token_secret_arn": splunk_arn,
        "splunk.firelens_image": SPLUNK_IMAGE,
        "splunk.event_index": "test_index",
    })
    cfn = synthesize(SRCEECSBlueGreen)
    plan = tf("ecs-app", dict(
        env_name="smaht-test", app_kind="smaht", srce=True, deployment_paradigm="blue_green",
        network=NETWORK, ecs_role_arn=ROLE, portal_repository_url=ex["RepoURL"],
        log_groups={"blue": "c4-logging-test-blue", "green": "c4-logging-test-green"},
        identities={"blue": "C4AppConfigTestBlue", "green": "C4AppConfigTestGreen"},
        certificate_arn=None if closed else CERT, bootstrap_closed=closed,
        staging_canary=source if canary else None,
        backend_tls=False if mode == "http-opt-out" else None, backend_tls_secret_arn=SECRET,
        srce_observability={
            "falcon": {"cid_secret_arn": falcon_arn, "sensor_image": ex["FalconSensorURL"] + "@" + DIGEST,
                       "entrypoint": ["/vendor/loader", "/application-entrypoint"]},
            "splunk": {"host": "hec.example.com", "token_secret_arn": splunk_arn, "image": SPLUNK_IMAGE,
                       "index": "test_index"},
        },
    ))
    for source_type, native_type in [
        ("AWS::ECS::Cluster", "aws_ecs_cluster"),
        ("AWS::ECS::TaskDefinition", "aws_ecs_task_definition"),
        ("AWS::ECS::Service", "aws_ecs_service"),
        ("AWS::ElasticLoadBalancingV2::LoadBalancer", "aws_lb"),
        ("AWS::ElasticLoadBalancingV2::TargetGroup", "aws_lb_target_group"),
        ("AWS::ElasticLoadBalancingV2::Listener", "aws_lb_listener"),
        ("AWS::CloudWatch::Alarm", "aws_cloudwatch_metric_alarm"),
    ]:
        assert len(cfn_resources(cfn, source_type)) == len(native(plan, native_type))
    if canary:
        assert {r["index"].split("-")[0] for r in resources(plan, "aws_ecs_service")} == {"blue"}
    expected_groups = cfn_resources(cfn, "AWS::EC2::SecurityGroup")
    for group in native(plan, "aws_security_group"):
        source_group = next(g for g in expected_groups if g["GroupDescription"] == group["description"])
        tf_rules = sorted(
            (rule["from_port"], kind, value)
            for rule in group["ingress"] or []
            for field, kind in [
                ("cidr_blocks", "CidrIp"), ("ipv6_cidr_blocks", "CidrIpv6"),
                ("prefix_list_ids", "SourcePrefixListId"), ("security_groups", "SourceSecurityGroupId"),
            ]
            for value in rule[field] or []
        )
        expected = [
            (resolve(rule["FromPort"]), kind, "lb" if kind == "SourceSecurityGroupId" else value)
            for rule in source_group.get("SecurityGroupIngress", [])
            for kind, value in rule.items()
            if kind in ("CidrIp", "CidrIpv6", "SourcePrefixListId", "SourceSecurityGroupId")
        ]
        assert [(port, kind, "lb" if kind == "SourceSecurityGroupId" else value)
                for port, kind, value in tf_rules] == sorted(expected)
    target_groups = {group["Name"]: group
                     for group in cfn_resources(cfn, "AWS::ElasticLoadBalancingV2::TargetGroup")}
    for group in native(plan, "aws_lb_target_group"):
        expected = target_groups[group["name"]]
        assert (group["protocol"], group["port"]) == (expected["Protocol"], resolve(expected["Port"]))
        assert group["health_check"][0]["protocol"] == expected["HealthCheckProtocol"]
    for task in native(plan, "aws_ecs_task_definition"):
        containers = json.loads(task["container_definitions"])
        expected_options = [lower_keys(resolve(r["ContainerDefinitions"], ex))
                            for r in cfn_resources(cfn, "AWS::ECS::TaskDefinition")]
        assert containers in expected_options
    if canary:
        for service in native(plan, "aws_ecs_service"):
            assert service["desired_count"] == 1
            assert max(strategy["base"] for strategy in service["capacity_provider_strategy"]) == 1


@pytest.mark.parametrize("github_builders", [False, True])
def test_srce_codebuild_gitlab_contract(tf, synthesis_config, synthesize, github_builders):
    sha = "7" * 40
    env = "smaht-test"
    repository = "https://git.example.com/example/portal"
    synthesis_config("smaht", "blue/green", {
        "vpc.id": NETWORK["vpc_id"], "codebuild.portal_source_type": "GITLAB_SELF_MANAGED",
        "codebuild.github_builders": github_builders, "codebuild.build_branch": sha,
        "codebuild.repo_url": repository,
        "codebuild.dhi_credentials_secret": "registry-test", "codebuild.dhi_base_image": "example.com/python:3.12",
    })
    cfn = synthesize(C4CodeBuild)
    plan = tf("codebuild", dict(
        env_name=env, app_kind="smaht", account_id=ACCOUNT, deployment_paradigm="blue_green",
        srce_application_network=NETWORK, excluded_subnet_ids=DB_SUBNETS + COMPUTE_SUBNETS,
        github_builders=github_builders, portal_source_type="GITLAB_SELF_MANAGED",
        portal_branch=sha, portal_repository=repository,
        portal_dhi={"credentials_secret_name": "registry-test", "base_image": "example.com/python:3.12"},
        github_credential_arn=GITHUB if github_builders else None,
        dockerhub_secret_arn=SECRET if github_builders else None,
        falcon_secret_arns=dict(cid=SECRET, client_id=SECRET, client_secret=SECRET) if github_builders else None,
    ))
    projects = native(plan, "aws_codebuild_project")
    source_projects = {p["Name"]: p for p in cfn_resources(cfn, "AWS::CodeBuild::Project")}
    assert {p["name"] for p in projects} == source_projects.keys()
    for project in projects:
        if project["source"][0]["type"] != "GITLAB_SELF_MANAGED":
            continue
        cf = source_projects[project["name"]]
        (source,) = project["source"]
        assert source["location"] == cf["Source"]["Location"]
        assert source["git_clone_depth"] == cf["Source"]["GitCloneDepth"] == 1
        assert not source["auth"] and not source["git_submodules_config"]
        assert project["source_version"] == cf["SourceVersion"] == sha
        assert project["vpc_config"][0]["subnets"] == NETWORK["private_subnet_ids"][:1]
        assert {v["name"]: (v["value"], v["type"]) for v in project["environment"][0]["environment_variable"]} == {
            v["Name"]: (resolve(v["Value"]), v.get("Type", "PLAINTEXT"))
            for v in cf["Environment"]["EnvironmentVariables"]
        }
    portal_role = next(r for r in resources(plan, "aws_iam_role") if r["index"] == "portal")
    portal_policy = next(r for r in native(plan, "aws_iam_role_policy") if r["role"] == portal_role["values"]["id"])
    source_role = next(r for r in cfn_resources(cfn, "AWS::IAM::Role")
                       if any(p["PolicyName"] == "CBCodeConnectionsSourcePolicy" for p in r["Policies"]))
    statements = [s for p in source_role["Policies"] if p["PolicyName"] in (
        "CBCodeConnectionsSourcePolicy", "CBDhiCredentialsAccess",
    ) for s in p["PolicyDocument"]["Statement"]]
    assert set(policy_statements(resolve(statements))) <= set(
        policy_statements(json.loads(portal_policy["policy"])["Statement"])
    )
    for r in resources(plan, "aws_iam_role_policy"):
        if r["index"] != "portal":
            assert "registry-test" not in r["values"]["policy"] and "codeconnections:" not in r["values"]["policy"]


@pytest.mark.parametrize("encryption", [False, True])
def test_srce_upload_role_and_key(tf, synthesis_config, synthesize, encryption):
    env = "smaht-test-srce"
    synthesis_config("smaht", "blue/green", {
        "ENCODED_ENV_NAME": env, "s3.bucket_encryption": encryption, "iam.omit_dev_role": True,
    })
    iam = tf("iam", dict(env_name=env, app_kind="smaht", ecosystem_resources=INVENTORY,
                         omit_dev_role=True, srce_upload_environments=[env]))
    cfn_iam = synthesize(C4IAM)
    assert len(native(iam, "aws_iam_role")) == len(cfn_resources(cfn_iam, "AWS::IAM::Role"))
    assert all(not r["name"].startswith("dev") for r in iam["resource_changes"])
    source = next(p for r in cfn_resources(cfn_iam, "AWS::IAM::Role") for p in r["Policies"]
                  if p["PolicyName"] == env + "-AssumeSRCEFileUploadRole")
    actual = next(r["values"] for r in resources(iam, "aws_iam_role_policy") if r["name"] == "srce_upload_assume")
    assert json.loads(actual["policy"]) == resolve(source["PolicyDocument"])
    datastore = tf("datastore", dict(
        env_name=env, variant="srce", private_subnet_ids=DB_SUBNETS, db_security_group_id="sg-db",
        https_security_group_id="sg-https", deploying_iam_user_arn=f"arn:aws:iam::{ACCOUNT}:user/test",
        iam_s3_federator_user_arn=f"arn:aws:iam::{ACCOUNT}:user/federator", iam_ecs_assumed_role_arn=ROLE,
        s3_bucket_encryption=encryption,
    ))
    cfn_store = synthesize(C4SRCEDatastore)
    (role,) = cfn_resources(cfn_store, "AWS::IAM::Role")
    (native_role,) = native(datastore, "aws_iam_role")
    assert native_role["name"] == role["RoleName"]
    assert json.loads(native_role["assume_role_policy"])["Statement"][0]["Principal"]["AWS"] == ROLE
    (native_policy,) = native(datastore, "aws_iam_role_policy")
    assert native_policy["name"] == role["Policies"][0]["PolicyName"]
    tf_policy = json.loads(native_policy["policy"])["Statement"]
    cf_policy = role["Policies"][0]["PolicyDocument"]["Statement"]
    assert policy_statements(tf_policy[:2]) == policy_statements(cf_policy[:2])
    if encryption:
        (key,) = native(datastore, "aws_kms_key")
        assert tf_policy[2]["Resource"] == key["arn"]
        source_key_statement = cfn_resources(cfn_store, "AWS::KMS::Key")[0]["KeyPolicy"]["Statement"][-1]
        assert json.loads(key["policy"])["Statement"][-1] == resolve(source_key_statement)
    else:
        assert len(tf_policy) == 2 and not native(datastore, "aws_kms_key")
    (system,) = [b for b in cfn_resources(cfn_store, "AWS::S3::Bucket") if b["BucketName"].endswith("-system")]
    rule = system["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
    assert rule["BlockedEncryptionTypes"]["EncryptionType"] == ["NONE"]
    (sse_s3,) = [r["values"] for r in resources(datastore, "aws_s3_bucket_server_side_encryption_configuration")
                 if r["name"] == "sse_s3"]
    assert sse_s3["rule"][0]["apply_server_side_encryption_by_default"][0]["sse_algorithm"] == "AES256"
    assert "blocked_encryption_types" not in sse_s3["rule"][0]  # pinned provider v5 schema


@pytest.mark.parametrize("managed", [False, True])
def test_srce_foursight_queue_policies_and_schedules(tf, managed):
    source = applied()["Resources"]
    runner_arn = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:example-runner"
    logical_ids = {"api": "ApiHandlerRole", "runner": "CheckRunnerRole",
                   **{name: f"{name}Role" for name in SCHEDULES}}
    runtime = dict(SCOPE.__dict__)
    runtime["account_id"] = runtime.pop("account")
    runtime.update(
        api_role_name="ApiHandlerRole", runner_role_name="CheckRunnerRole", check_runner_arn=runner_arn,
        log_group_prefix=generated_name_prefix(STACK, logical_ids.values()),
        schedule_role_names={name: logical_ids[name] for name in SCHEDULES},
        startup_policy_names={key: f"{role}Policy" for key, role in logical_ids.items()},
    )
    cidrs = ["198.51.100.7/32", "203.0.113.9/32"]
    plan = tf("foursight-srce", dict(
        app_name="foursight-smaht", stage="prod", managed_check_queue=managed,
        runtime=runtime if managed else None, schedules_enabled=False,
        schedules={name: dict(
            rule_name=name, expression=source[name]["Properties"]["Events"][f"{name}Event"]["Properties"]["Schedule"],
            function_arn=f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{name}",
            target_id=name, permission_id=f"{name}Permission",
        ) for name in SCHEDULES} if managed else {},
        api_source_cidrs=cidrs if managed else [],
    ))
    if not managed:
        assert not plan.get("resource_changes")
        return
    (queue,) = native(plan, "aws_sqs_queue")
    cfn_queue = source[CHECK_QUEUE]["Properties"]
    assert (queue["name"], queue["visibility_timeout_seconds"], queue["message_retention_seconds"],
            queue["sqs_managed_sse_enabled"]) == (
        cfn_queue["QueueName"], cfn_queue["VisibilityTimeout"],
        cfn_queue["MessageRetentionPeriod"], cfn_queue["SqsManagedSseEnabled"],
    )
    assert len(native(plan, "aws_iam_role")) == len(logical_ids)
    assert {r["role"] for r in native(plan, "aws_iam_role_policy")} == set(logical_ids.values())
    for policy in resources(plan, "aws_iam_role_policy"):
        actual = policy["values"]
        logical_role = logical_ids[policy["index"]]
        if policy["name"] == "startup":
            expected = source[logical_role]["Properties"]["Policies"][0]["PolicyDocument"]
        else:
            expected = source[actual["name"]]["Properties"]["PolicyDocument"]
            assert {"Ref": logical_role} in source[actual["name"]]["Properties"]["Roles"]
        resolved = json.dumps(expected).replace(
            json.dumps({"Fn::GetAtt": [CHECK_QUEUE, "Arn"]}), json.dumps(queue["arn"]),
        ).replace(json.dumps({"Fn::GetAtt": ["CheckRunner", "Arn"]}), json.dumps(runner_arn))
        assert policy_statements(json.loads(actual["policy"])["Statement"]) == policy_statements(
            json.loads(resolved)["Statement"]
        )
    rules = native(plan, "aws_cloudwatch_event_rule")
    assert {rule["name"] for rule in rules} == set(SCHEDULES)
    assert {rule["state"] for rule in rules} == {"DISABLED"}
    assert len(native(plan, "aws_cloudwatch_event_target")) == len(native(plan, "aws_lambda_permission")) == len(rules)
    assert json.loads(plan["output_changes"]["api_source_policy"]["after"]) == source_cidr_policy(cidrs)


def test_srce_sentieon_compute_only(tf, synthesis_config, synthesize):
    ami = "ami-0123456789abcdef0"
    synthesis_config("smaht", extra={"sentieon.ami_id": ami, "vpc.cidr": NETWORK["cidr_block"]})
    source = synthesize(C4SRCESentieonSupport)
    plan = tf("srce-sentieon", dict(
        env_name="smaht-test", ami=ami, application_cidr=NETWORK["cidr_block"],
        compute_network=dict(
            vpc_id="vpc-0ccccccccccccccc1", cidr_block="10.30.0.0/16", private_subnet_ids=COMPUTE_SUBNETS,
        ),
    ))
    (instance,) = native(plan, "aws_instance")
    (expected,) = cfn_resources(source, "AWS::EC2::Instance")
    assert (instance["ami"], instance["instance_type"], instance["associate_public_ip_address"]) == (
        expected["ImageId"], expected["InstanceType"], expected["NetworkInterfaces"][0]["AssociatePublicIpAddress"]
    )
    assert instance["subnet_id"] == COMPUTE_SUBNETS[0]
    assert base64.b64decode(instance["user_data_base64"]).decode() == "".join(
        expected["UserData"]["Fn::Base64"]["Fn::Join"][1]
    )
    (volume,) = instance["root_block_device"]
    assert volume["encrypted"] and volume["volume_type"] == "gp3" and volume["volume_size"] == 20
    (sg,) = native(plan, "aws_security_group")
    assert {(r["from_port"], cidr) for r in sg["ingress"] for cidr in r["cidr_blocks"]} == {
        (r["FromPort"], r["CidrIp"]) for r in cfn_resources(source, "AWS::EC2::SecurityGroupIngress")
    }
    assert {r["from_port"] for r in sg["egress"]} == {443}
    (ssm,) = native(plan, "aws_iam_role_policy_attachment")
    (source_role,) = cfn_resources(source, "AWS::IAM::Role")
    assert [ssm["policy_arn"]] == source_role["ManagedPolicyArns"]


@pytest.mark.parametrize("bad_cidr", ["0.0.0.0/0", "8.0.0.0/6", "198.51.100.7/24", "fc00::/7"])
def test_foursight_refuses_non_public_or_noncanonical_source(tf, bad_cidr):
    with pytest.raises(AssertionError, match="public source CIDRs|canonical public networks"):
        tf("foursight-srce", dict(app_name="foursight-smaht", stage="prod", api_source_cidrs=[bad_cidr]))


def test_srce_redis_preferred_az(tf, synthesis_config, synthesize):
    from src.parts.srce_redis import C4SRCERedis

    az = "us-east-1a"
    synthesis_config("smaht", extra={"redis.preferred_az": az})
    (source,) = cfn_resources(synthesize(C4SRCERedis), "AWS::ElastiCache::ReplicationGroup")
    vars = dict(env_name="smaht-test", private_subnet_ids=DB_SUBNETS,
                application_security_group_id="sg-db-app", preferred_az=az)
    (actual,) = native(tf("redis", vars), "aws_elasticache_replication_group")
    assert actual["preferred_cache_cluster_azs"] == source["PreferredCacheClusterAZs"] == [az]
    with pytest.raises(AssertionError, match="preferred AZ requires one"):
        tf("redis", dict(vars, node_count=2))
