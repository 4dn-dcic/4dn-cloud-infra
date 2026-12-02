"""
``foursight.managed_check_queue`` / ``foursight.least_privilege_iam`` / ``foursight.schedules_enabled``:
the opt-in runtime shape of the ``foursight-srce`` stack (src/foursight_srce_runtime.py).

Documentation-range account and placeholder names only; no deployment's real identifiers belong here.
"""
import argparse
import copy
import json
import os
import subprocess
import sys

import pytest
import yaml
from unittest import mock

from src.base import ConfigManager
from src.constants import Settings
from src.foursight_srce_runtime import (
    API_HANDLER_RUNTIME_POLICY, CHECK_QUEUE, CHECK_RUNNER_RUNTIME_POLICY, SCHEDULE_RUNTIME_POLICY,
    FoursightSrceRuntimeError, RuntimeOptions, RuntimeScope, apply_runtime_template, apply_to_package,
    check_queue_name, configured_runtime_options, generated_name_prefix, search_domain_from_url,
)
from src.stack import C4FoursightSMAHTSRCEStack

ACCOUNT = '123456789012'
STACK = 'c4-foursight-srce-example-env-stack'
SCOPE = RuntimeScope(account=ACCOUNT, region='us-east-1', env_name='example-env',
                     identity='C4AppConfigExampleEnvFoursight', env_bucket='example-env-foursight-envs',
                     results_bucket='example-env-foursight-results', system_bucket='example-env-application-system',
                     search_domain='os-example-env-blue')
ALL_ON = RuntimeOptions(managed_check_queue=True, least_privilege_iam=True, schedules_enabled=False)
QUEUE_NAME = 'foursight-smaht-prod-check_queue'

SCHEDULES = ['ManualChecks', 'MorningChecks', 'TenMinChecks', 'FifteenMinChecks', 'FifteenMinChecks2',
             'FifteenMinChecks3', 'HourlyChecks', 'HourlyChecks2', 'MondayChecks', 'MonthlyChecks']


def chalice_shaped_template():
    """ What chalice emits for Foursight: one function and one role per handler, broad shared policy. """
    broad = {'PolicyDocument': {'Version': '2012-10-17', 'Statement': [
        {'Effect': 'Allow', 'Action': ['s3:*', 'sqs:*', 'lambda:*'], 'Resource': '*'}]}}

    def function(name, events=None):
        props = {'Handler': f'app.{name}', 'Role': {'Fn::GetAtt': [f'{name}Role', 'Arn']}, 'Runtime': 'python3.11'}
        if events:
            props['Events'] = events
        return {'Type': 'AWS::Serverless::Function', 'Properties': props}

    resources = {}
    for name in ['APIHandler', 'CheckRunner'] + SCHEDULES:
        role = 'ApiHandlerRole' if name == 'APIHandler' else f'{name}Role'
        events = {f'{name}Event': {'Type': 'Schedule', 'Properties': {'Schedule': 'rate(1 hour)'}}} \
            if name in SCHEDULES else None
        resources[name] = function(name, events)
        resources[name]['Properties']['Role'] = {'Fn::GetAtt': [role, 'Arn']}
        resources[role] = {'Type': 'AWS::IAM::Role', 'Properties': {
            'AssumeRolePolicyDocument': {}, 'Policies': [dict(copy.deepcopy(broad), PolicyName=f'{role}Policy')]}}
    resources['RestAPI'] = {'Type': 'AWS::Serverless::Api', 'Properties': {'StageName': 'api'}}
    return {'AWSTemplateFormatVersion': '2010-09-09', 'Transform': 'AWS::Serverless-2016-10-31',
            'Resources': resources}


def applied(options=ALL_ON, template=None):
    return apply_runtime_template(template or chalice_shaped_template(), options, stack_name=STACK,
                                  queue_name=QUEUE_NAME, scope=SCOPE)


def statements(document):
    return {s['Sid']: (s['Action'], s['Resource']) for s in document['Statement']}


# ---------------------------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------------------------

def settings(**values):
    return mock.patch.object(ConfigManager, 'get_config_setting',
                             lambda key, default=None, **kw: values.get(key, default))


def test_absent_settings_change_nothing():
    with settings():
        options = configured_runtime_options()
    assert options == RuntimeOptions() and not options.active
    template = chalice_shaped_template()
    assert apply_runtime_template(copy.deepcopy(template), options, stack_name=STACK,
                                  queue_name=QUEUE_NAME) == template


def test_least_privilege_needs_the_managed_queue():
    with settings(**{Settings.FOURSIGHT_LEAST_PRIVILEGE_IAM: True}):
        with pytest.raises(FoursightSrceRuntimeError, match=Settings.FOURSIGHT_MANAGED_CHECK_QUEUE):
            configured_runtime_options()


@pytest.mark.parametrize('key', [Settings.FOURSIGHT_MANAGED_CHECK_QUEUE, Settings.FOURSIGHT_LEAST_PRIVILEGE_IAM,
                                 Settings.FOURSIGHT_SCHEDULES_ENABLED])
def test_a_non_boolean_setting_is_refused(key):
    with settings(**{key: 'yes'}):
        with pytest.raises(FoursightSrceRuntimeError, match=key):
            configured_runtime_options()


@pytest.mark.parametrize('url', [
    'vpc-os-example-env-blue-abcdefghijklmnopqrstuvwxyz.us-east-1.es.amazonaws.com:443',
    'https://vpc-os-example-env-blue-abcdefghijklmnopqrstuvwxyz.us-east-1.es.amazonaws.com',
    'search-os-example-env-blue-abcdefghijklmnopqrstuvwxyz.us-east-1.es.amazonaws.com:443',
])
def test_the_search_domain_comes_from_the_configured_endpoint(url):
    assert search_domain_from_url(url) == 'os-example-env-blue'


@pytest.mark.parametrize('url', [None, '', 'localhost:9200', 'example.org:443', 'vpc-x.us-east-1.es.amazonaws.com'])
def test_an_endpoint_without_a_domain_is_refused(url):
    with pytest.raises(FoursightSrceRuntimeError, match=Settings.FOURSIGHT_ES_URL):
        search_domain_from_url(url)


def test_the_queue_name_is_the_one_foursight_looks_up():
    stage_module = pytest.importorskip('foursight_core.stage')
    with mock.patch.dict(os.environ, {'chalice_stage': 'prod'}):
        assert check_queue_name('foursight-smaht', 'prod') == \
            stage_module.Stage('foursight-smaht').get_queue_name() == QUEUE_NAME


def test_the_log_prefix_is_shared_by_every_generated_role_and_function_name():
    logical_ids = list(chalice_shaped_template()['Resources'])
    prefix = generated_name_prefix(STACK, logical_ids)
    for logical_id in logical_ids:  # CloudFormation: <stack part>-<logical id>-<12 random>, at most 64
        keep = 64 - 12 - 2 - len(logical_id)
        assert f'{STACK[:keep]}-{logical_id}-ABCDEFGHIJKL'.startswith(prefix)
    assert prefix == STACK[:64 - 12 - 2 - len('FifteenMinChecks2Role')].rstrip('-')


# ---------------------------------------------------------------------------------------------
# The template
# ---------------------------------------------------------------------------------------------

def test_the_check_queue_has_foursights_own_name_and_attributes():
    template = applied(RuntimeOptions(managed_check_queue=True))
    assert template['Resources'][CHECK_QUEUE] == {'Type': 'AWS::SQS::Queue', 'Properties': {
        'QueueName': QUEUE_NAME, 'VisibilityTimeout': 900, 'MessageRetentionPeriod': 3600,
        'SqsManagedSseEnabled': True}}
    # The queue alone leaves chalice's roles alone.
    assert template['Resources']['ApiHandlerRole'] == chalice_shaped_template()['Resources']['ApiHandlerRole']


def test_every_schedule_is_disabled_and_nothing_else_changes():
    template = applied(RuntimeOptions(schedules_enabled=False))
    original = chalice_shaped_template()
    for name in SCHEDULES:
        event = template['Resources'][name]['Properties']['Events'][f'{name}Event']
        assert event['Properties'] == {'Schedule': 'rate(1 hour)', 'Enabled': False}
        template['Resources'][name]['Properties']['Events'][f'{name}Event']['Properties'].pop('Enabled')
    assert template == original


def test_roles_keep_only_creation_needs_and_the_api_handler_its_ui_grants_inline():
    resources = applied()['Resources']
    logs = [f'arn:aws:logs:us-east-1:{ACCOUNT}:log-group:/aws/lambda/c4-foursight-srce-example-env*',
            f'arn:aws:logs:us-east-1:{ACCOUNT}:log-group:/aws/lambda/c4-foursight-srce-example-env*:*']
    base = ['InertStageLogsOwnLogGroupsOnly', 'LambdaVpcEniRequiredAtCreate']
    for logical_id, resource in resources.items():
        if resource['Type'] != 'AWS::IAM::Role':
            continue
        (policy,) = resource['Properties']['Policies']
        assert policy['PolicyName'] == f'{logical_id}Policy'  # chalice's name: a rename would rewrite the role
        sids = [s['Sid'] for s in policy['PolicyDocument']['Statement']]
        assert sids[:2] == base
        assert statements(policy['PolicyDocument'])['InertStageLogsOwnLogGroupsOnly'][1] == logs
        if logical_id != 'ApiHandlerRole':
            assert sids == base
    api = statements(resources['ApiHandlerRole']['Properties']['Policies'][0]['PolicyDocument'])
    assert list(api) == base + [
        'FoursightOwnIdentityRead', 'FoursightEnvAndResultsList', 'FoursightEnvAndResultsRead',
        'FoursightPortalAccessKeyRead', 'FoursightBlueSearchRead', 'FoursightInitFindCheckRunner',
        'FoursightResultsIndexCreate', 'FoursightCheckQueueRead']
    assert api['FoursightOwnIdentityRead'][1] == [
        f'arn:aws:secretsmanager:us-east-1:{ACCOUNT}:secret:C4AppConfigExampleEnvFoursight-*']
    assert api['FoursightPortalAccessKeyRead'][1] == [
        'arn:aws:s3:::example-env-application-system/access_key_foursight']
    assert api['FoursightBlueSearchRead'][1] == [f'arn:aws:es:us-east-1:{ACCOUNT}:domain/os-example-env-blue/*']
    assert api['FoursightResultsIndexCreate'] == (
        ['es:ESHttpPut'], [f'arn:aws:es:us-east-1:{ACCOUNT}:domain/os-example-env-blue/example-env-foursight-results'])
    assert api['FoursightCheckQueueRead'] == (['sqs:GetQueueUrl', 'sqs:GetQueueAttributes'],
                                              [{'Fn::GetAtt': [CHECK_QUEUE, 'Arn']}])


def test_api_runner_and_schedule_grants_are_separate_attached_policies():
    resources = applied()['Resources']
    queue, runner = [{'Fn::GetAtt': [CHECK_QUEUE, 'Arn']}], [{'Fn::GetAtt': ['CheckRunner', 'Arn']}]
    api = resources[API_HANDLER_RUNTIME_POLICY]['Properties']
    assert api['PolicyName'] == API_HANDLER_RUNTIME_POLICY and api['Roles'] == [{'Ref': 'ApiHandlerRole'}]
    assert statements(api['PolicyDocument']) == {
        'FoursightKnownAccountsRead': (['s3:GetObject'],
                                       ['arn:aws:s3:::example-env-application-system/known_accounts']),
        'FoursightAccountAlias': (['iam:ListAccountAliases'], '*'),
        'FoursightUiQueueCheck': (['sqs:SendMessage'], queue),
        'FoursightUiInvokeCheckRunner': (['lambda:InvokeFunction'], runner),
    }
    check_runner = resources[CHECK_RUNNER_RUNTIME_POLICY]['Properties']
    assert check_runner['Roles'] == [{'Ref': 'CheckRunnerRole'}]
    granted = statements(check_runner['PolicyDocument'])
    assert granted['FoursightCheckQueueConsume'][1] == queue and granted['FoursightInvokeCheckRunnerSelf'][1] == runner
    assert granted['FoursightResultsReadWrite'] == (['s3:GetObject', 's3:PutObject'],
                                                    ['arn:aws:s3:::example-env-foursight-results/*'])
    assert granted['FoursightResultsIndexWrite'][1] == [
        f'arn:aws:es:us-east-1:{ACCOUNT}:domain/os-example-env-blue/example-env-foursight-results',
        f'arn:aws:es:us-east-1:{ACCOUNT}:domain/os-example-env-blue/example-env-foursight-results/*']
    schedule = resources[SCHEDULE_RUNTIME_POLICY]['Properties']
    assert schedule['Roles'] == [{'Ref': role} for role in sorted(f'{name}Role' for name in SCHEDULES)]
    assert statements(schedule['PolicyDocument'])['FoursightCheckQueueSend'] == (
        ['sqs:GetQueueUrl', 'sqs:SendMessage'], queue)
    assert statements(schedule['PolicyDocument'])['FoursightInvokeCheckRunner'][1] == runner
    # Nothing in any grant names a resource outside this deployment, or a function by its generated name.
    text = json.dumps({k: resources[k] for k in (API_HANDLER_RUNTIME_POLICY, CHECK_RUNNER_RUNTIME_POLICY,
                                                 SCHEDULE_RUNTIME_POLICY)})
    assert ':function:' not in text and 's3:*' not in text and 'sqs:*' not in text


def test_attached_policies_never_feed_back_into_a_role_or_function():
    """ Cycle-free and role-neutral: nothing references the attached policies, and they reference only
        roles, the queue and the check-runner function. """
    resources = applied()['Resources']
    attached = {API_HANDLER_RUNTIME_POLICY, CHECK_RUNNER_RUNTIME_POLICY, SCHEDULE_RUNTIME_POLICY}
    others = json.dumps({k: v for k, v in resources.items() if k not in attached})
    assert not any(name in others for name in attached)
    for name in attached:
        assert 'DependsOn' not in resources[name]


@pytest.mark.parametrize('owned', [CHECK_QUEUE, API_HANDLER_RUNTIME_POLICY])
def test_a_merge_template_cannot_supply_what_the_settings_own(owned):
    template = chalice_shaped_template()
    template['Resources'][owned] = {'Type': 'AWS::SQS::Queue', 'Properties': {}}
    with pytest.raises(FoursightSrceRuntimeError, match=owned):
        applied(template=template)


def test_an_unexpected_function_or_missing_check_runner_is_refused():
    template = chalice_shaped_template()
    template['Resources']['Extra'] = {'Type': 'AWS::Serverless::Function',
                                      'Properties': {'Role': {'Fn::GetAtt': ['ExtraRole', 'Arn']}}}
    template['Resources']['ExtraRole'] = {'Type': 'AWS::IAM::Role', 'Properties': {'Policies': [{}]}}
    with pytest.raises(FoursightSrceRuntimeError, match='ExtraRole'):
        applied(template=template)
    template = chalice_shaped_template()
    del template['Resources']['CheckRunner']
    with pytest.raises(FoursightSrceRuntimeError, match='CheckRunner'):
        applied(template=template)


def test_off_leaves_the_packaged_file_untouched_and_on_needs_a_package(tmp_path):
    sam = tmp_path / 'sam.yaml'
    sam.write_text('Resources: {}\n# chalice output, byte for byte\n')
    before = sam.read_bytes()
    assert apply_to_package(str(tmp_path), RuntimeOptions(), stack_name=STACK, queue_name=QUEUE_NAME) is None
    assert sam.read_bytes() == before
    with pytest.raises(FoursightSrceRuntimeError, match='chalice package did not complete'):
        apply_to_package(str(tmp_path / 'missing'), ALL_ON, stack_name=STACK, queue_name=QUEUE_NAME, scope=SCOPE)


def test_the_srce_stack_passes_options_and_scope_to_packaging():
    stack = C4FoursightSMAHTSRCEStack.__new__(C4FoursightSMAHTSRCEStack)
    stack.name = mock.Mock(stack_name=STACK)
    stack.security_ids, stack.subnet_ids = ['sg-0aaaaaaaaaaaaaaa1'], ['subnet-0aaaaaaaaaaaaaaa1']
    stack.global_env_bucket, stack.trial_creds, stack.api_source_cidrs = SCOPE.env_bucket, {}, None
    stack.runtime_options = ALL_ON
    args = argparse.Namespace(foursight_identity=SCOPE.identity, merge_template=None, output_file='out',
                              stage='prod', trial=True)
    with mock.patch('src.stack.configured_runtime_scope', return_value=SCOPE) as scope, \
            mock.patch.object(ConfigManager, 'validate_and_source_configuration'), \
            mock.patch.object(C4FoursightSMAHTSRCEStack.PackageDeploy, 'build_config_and_package') as package:
        stack.package_foursight_stack(args)
    assert scope.call_args.args[:2] == (SCOPE.identity, SCOPE.env_bucket)  # the identity actually deployed
    assert package.call_args.kwargs['runtime_options'] == ALL_ON
    assert package.call_args.kwargs['runtime_scope'] == SCOPE


def test_the_srce_variant_pins_the_amazon_linux_2_git_layer_only_for_itself():
    from src.stack import C4FoursightSMAHTStack
    assert C4FoursightSMAHTSRCEStack.PackageDeploy.CONFIG_BASE['layers'] == [
        'arn:aws:lambda:us-east-1:553035198032:layer:git:11']
    assert C4FoursightSMAHTStack.PackageDeploy.CONFIG_BASE['layers'] is not \
        C4FoursightSMAHTSRCEStack.PackageDeploy.CONFIG_BASE['layers']


# ---------------------------------------------------------------------------------------------
# What deploys: real chalice package -> these settings -> real SAM transform (no AWS)
# ---------------------------------------------------------------------------------------------

def offline_aws_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith('AWS_')}
    env.update(AWS_DEFAULT_REGION='us-east-1', AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull)
    return env


APP = """from chalice import Chalice
app = Chalice(app_name='fs')


@app.route('/')
def index():
    return {}


@app.lambda_function(name='check_runner')
def check_runner(event, context):
    return {}


@app.schedule('rate(1 hour)')
def hourly_checks(event):
    return {}
"""


def package_and_transform(tmp_path, options):
    project = tmp_path / 'project'
    (project / '.chalice').mkdir(parents=True)
    (project / 'app.py').write_text(APP)
    (project / 'requirements.txt').write_text('')
    (project / '.chalice' / 'policy-prod.json').write_text(json.dumps(
        {'Version': '2012-10-17', 'Statement': [{'Effect': 'Allow', 'Action': 's3:*', 'Resource': '*'}]}))
    (project / '.chalice' / 'config.json').write_text(json.dumps(
        {'version': '2.0', 'app_name': 'fs',
         'stages': {'prod': {'api_gateway_stage': 'api', 'autogen_policy': False}}}))
    out = tmp_path / 'package'
    command = [sys.executable, '-c', 'import sys; from chalice.cli import main; sys.exit(main())',
               'package', '--stage', 'prod', '--pkg-format', 'cloudformation', '--template-format', 'yaml', str(out)]
    result = subprocess.run(command, cwd=project, capture_output=True, text=True, env=offline_aws_env())
    assert result.returncode == 0, result.stderr[-2000:]
    apply_to_package(str(out), options, stack_name=STACK, queue_name='fs-prod-check_queue', scope=SCOPE)
    sam = yaml.safe_load((out / 'sam.yaml').read_text())
    for resource in sam['Resources'].values():
        if resource['Type'] == 'AWS::Serverless::Function':
            resource['Properties']['CodeUri'] = 's3://bucket/deployment.zip'

    from samtranslator.translator.transform import transform

    class NoManagedPolicies:
        def load(self):
            return {}

    with mock.patch.dict(os.environ, {'AWS_DEFAULT_REGION': 'us-east-1'}):
        cfn = transform(sam, {'AWS::Region': 'us-east-1', 'AWS::AccountId': ACCOUNT, 'AWS::Partition': 'aws'},
                        NoManagedPolicies())['Resources']
    return sam, cfn


def dependencies(resource):
    found = set()

    def walk(node):
        if isinstance(node, dict):
            if 'Ref' in node and isinstance(node['Ref'], str):
                found.add(node['Ref'])
            if 'Fn::GetAtt' in node:
                found.add(node['Fn::GetAtt'][0])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(resource.get('Properties', {}))
    depends_on = resource.get('DependsOn', [])
    found.update([depends_on] if isinstance(depends_on, str) else depends_on)
    return found


def test_the_deployed_template_is_acyclic_scoped_and_has_disabled_rules(tmp_path):
    sam, cfn = package_and_transform(tmp_path, ALL_ON)
    assert {'APIHandler', 'CheckRunner', 'HourlyChecks', 'ApiHandlerRole', 'CheckRunnerRole',
            'HourlyChecksRole'} <= set(sam['Resources'])
    graph = {k: dependencies(v) & set(cfn) for k, v in cfn.items()}
    visiting, done = set(), set()

    def visit(node, path):
        assert node not in visiting, f"dependency cycle: {path + [node]}"
        if node in done:
            return
        visiting.add(node)
        for child in graph[node]:
            visit(child, path + [node])
        visiting.discard(node)
        done.add(node)
    for node in graph:
        visit(node, [])
    rules = {k: v for k, v in cfn.items() if v['Type'] == 'AWS::Events::Rule'}
    assert rules and all(r['Properties']['State'] == 'DISABLED' for r in rules.values())
    assert cfn[CHECK_QUEUE]['Properties']['QueueName'] == 'fs-prod-check_queue'
    roles = {k: v for k, v in cfn.items() if v['Type'] == 'AWS::IAM::Role'}
    assert 's3:*' not in json.dumps(roles)
    assert cfn[SCHEDULE_RUNTIME_POLICY]['Properties']['Roles'] == [{'Ref': 'HourlyChecksRole'}]


def test_with_every_setting_off_chalice_output_deploys_unchanged(tmp_path):
    sam, cfn = package_and_transform(tmp_path, RuntimeOptions())
    assert CHECK_QUEUE not in cfn and API_HANDLER_RUNTIME_POLICY not in cfn
    rules = [v for v in cfn.values() if v['Type'] == 'AWS::Events::Rule']
    assert rules and all(r['Properties'].get('State', 'ENABLED') == 'ENABLED' for r in rules)
    assert 's3:*' in json.dumps(sam['Resources']['HourlyChecksRole'])
