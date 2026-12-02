""" Opt-in runtime shape for the SRCE Foursight stack (``foursight-srce`` only).

    Chalice gives every Foursight role the broad, shared ``.chalice/policy-prod.json``, leaves the
    check queue for Foursight to create at runtime (which needs ``sqs:CreateQueue``), and enables
    every schedule. Three default-off settings replace that for an SRCE deployment by post-processing
    the ``sam.yaml`` chalice writes:

    * ``foursight.managed_check_queue`` - the stack owns Foursight's check queue
      (``FoursightCheckQueue``) under the name Foursight looks up, with Foursight's own attributes.
    * ``foursight.least_privilege_iam`` (requires the managed queue) - each role gets only what its
      function uses, scoped to this deployment's own secret, buckets, queue, search domain and
      functions; separate API, check-runner and schedule grants.
    * ``foursight.schedules_enabled: false`` - every scheduled function's rule is created DISABLED.

    The resource names, policy names, statement IDs and statement order below are those of the
    deployed SRCE stack and must not be tidied: a role's inline ``Policies`` is a property of the
    role, and changing it makes CloudFormation re-evaluate Role -> Function -> Rule ->
    Lambda::Permission, which surfaces as a conditional *replacement* of every schedule permission.
    Grants added after deployment therefore live in separate attached ``AWS::IAM::Policy`` resources
    (``Roles: [Ref ...]``), which depend on the roles but are depended on by nothing, so they never
    form a cycle and never touch a role or a function. That is also why the logical IDs keep their
    deployment-era ``...Runtime125`` names: renaming one replaces the policy.

    ARNs are literal, computed at package time from configuration (account, region, ``ENV_NAME``
    bucket naming, the Foursight identity and ``foursight.es_url``) the same way chalice already bakes
    in literal subnet and security-group IDs. Only the check-runner function, whose name
    CloudFormation generates, is referenced with ``Fn::GetAtt``.

    Not expressible in the template, and so an operator handoff (see docs/source/deploy_srce.rst):
    KMS grants on the datastore key for these roles, the Foursight GAC values, the global-env bucket
    entries, the ``known_accounts`` object and the account alias.
"""
import os
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import urlparse

import yaml
from dcicutils.cloudformation_utils import camelize

from .base import ConfigManager
from .constants import Settings

API_HANDLER = 'APIHandler'
API_HANDLER_ROLE = 'ApiHandlerRole'
CHECK_RUNNER = 'CheckRunner'
CHECK_RUNNER_ROLE = 'CheckRunnerRole'
CHECK_QUEUE = 'FoursightCheckQueue'
API_HANDLER_RUNTIME_POLICY = 'FoursightApiHandlerRuntime125'
CHECK_RUNNER_RUNTIME_POLICY = 'FoursightCheckRunnerRuntime125'
SCHEDULE_RUNTIME_POLICY = 'FoursightScheduleRuntime125'

#: foursight_core.sqs_utils.SQS.get_sqs_queue() creates the queue with these when it is missing.
CHECK_QUEUE_VISIBILITY_TIMEOUT = 900
CHECK_QUEUE_MESSAGE_RETENTION = 3600

#: Fixed object keys Foursight reads from the portal's system bucket.
PORTAL_ACCESS_KEY = 'access_key_foursight'
KNOWN_ACCOUNTS_KEY = 'known_accounts'

#: CloudFormation names a stack's IAM roles and Lambda functions ``<stack>-<logical id>-<12 random>``
#: within 64 characters, truncating the stack-name part. See generated_name_prefix().
_GENERATED_NAME_LIMIT = 64
_GENERATED_SUFFIX_LENGTH = 12

_VERSION = '2012-10-17'


class FoursightSrceRuntimeError(ValueError):
    pass


@dataclass(frozen=True)
class RuntimeOptions:
    managed_check_queue: bool = False
    least_privilege_iam: bool = False
    schedules_enabled: bool = True

    @property
    def active(self):
        return self.managed_check_queue or self.least_privilege_iam or not self.schedules_enabled


@dataclass(frozen=True)
class RuntimeScope:
    """ What the least-privilege grants are scoped to; every field comes from configuration. """
    account: str
    region: str
    env_name: str
    identity: str
    env_bucket: str
    results_bucket: str
    system_bucket: str
    search_domain: str


def _bool_setting(key, default):
    value = ConfigManager.get_config_setting(key, default=default)
    if not isinstance(value, bool):
        raise FoursightSrceRuntimeError(f"{key} must be true or false, not {value!r}.")
    return value


def configured_runtime_options():
    """ The validated settings (call inside ``ConfigManager.validate_and_source_configuration()``).
        All absent means chalice's output is left exactly as it is. """
    options = RuntimeOptions(
        managed_check_queue=_bool_setting(Settings.FOURSIGHT_MANAGED_CHECK_QUEUE, False),
        least_privilege_iam=_bool_setting(Settings.FOURSIGHT_LEAST_PRIVILEGE_IAM, False),
        schedules_enabled=_bool_setting(Settings.FOURSIGHT_SCHEDULES_ENABLED, True),
    )
    if options.least_privilege_iam and not options.managed_check_queue:
        raise FoursightSrceRuntimeError(
            f"{Settings.FOURSIGHT_LEAST_PRIVILEGE_IAM} requires {Settings.FOURSIGHT_MANAGED_CHECK_QUEUE}: without"
            f" the stack-managed queue Foursight must create its queue itself, which these grants do not allow.")
    return options


def search_domain_from_url(es_url):
    """ The OpenSearch domain name in a ``foursight.es_url`` endpoint, which AWS forms as
        ``vpc-<domain>-<id>.<region>.es.amazonaws.com`` (``search-`` for a public endpoint). """
    if not es_url:
        raise FoursightSrceRuntimeError(
            f"{Settings.FOURSIGHT_LEAST_PRIVILEGE_IAM} needs {Settings.FOURSIGHT_ES_URL}: the search grants are"
            f" scoped to the domain Foursight is configured to use.")
    text = str(es_url).strip()
    host = urlparse(text if '//' in text else f'//{text}').hostname or ''
    label = host.split('.', 1)[0]
    for prefix in ('vpc-', 'search-'):
        if label.startswith(prefix) and host.endswith('.es.amazonaws.com') and label.count('-') >= 2:
            return label[len(prefix):].rsplit('-', 1)[0]
    raise FoursightSrceRuntimeError(
        f"{Settings.FOURSIGHT_ES_URL} {es_url!r} is not an OpenSearch domain endpoint"
        f" (vpc-<domain>-<id>.<region>.es.amazonaws.com); cannot scope the search grants.")


def configured_runtime_scope(identity, env_bucket, region):
    """ The grant scope from the sourced configuration (call inside
        ``ConfigManager.validate_and_source_configuration()``). """
    return RuntimeScope(
        account=str(ConfigManager.get_config_setting(Settings.ACCOUNT_NUMBER)),
        region=region,
        env_name=ConfigManager.get_config_setting(Settings.ENV_NAME),
        identity=identity,
        env_bucket=env_bucket,
        results_bucket=ConfigManager.resolve_bucket_name(ConfigManager.FSBucketTemplate.RESULTS),
        system_bucket=ConfigManager.resolve_bucket_name(ConfigManager.AppBucketTemplate.SYSTEM),
        search_domain=search_domain_from_url(ConfigManager.get_config_setting(Settings.FOURSIGHT_ES_URL,
                                                                              default=None)),
    )


def check_queue_name(app_name, stage):
    """ The queue foursight_core looks up: ``Stage(FOURSIGHT_PREFIX).get_queue_name()``, where the prefix is
        the chalice app name and the stage is the chalice stage. """
    return '-'.join([app_name, stage, 'check_queue'])


def generated_name_prefix(stack_name, logical_ids):
    """ The longest prefix every role and function name CloudFormation generates for ``logical_ids`` in
        ``stack_name`` is guaranteed to share: the stack-name part left after the longest logical ID. """
    keep = _GENERATED_NAME_LIMIT - _GENERATED_SUFFIX_LENGTH - 2 - max(len(i) for i in logical_ids)
    prefix = stack_name[:max(keep, 0)].rstrip('-')
    if not prefix:
        raise FoursightSrceRuntimeError(f"Cannot derive a log-group prefix for stack {stack_name!r}.")
    return prefix


def _statement(sid, actions, resources):
    return {'Action': list(actions), 'Effect': 'Allow', 'Resource': resources, 'Sid': sid}


def _document(statements):
    return {'Statement': statements, 'Version': _VERSION}


def _get_att(logical_id):
    return {'Fn::GetAtt': [logical_id, 'Arn']}


class _Arns:

    def __init__(self, scope: RuntimeScope, log_prefix):
        self.scope = scope
        self.log_prefix = log_prefix

    def _regional(self, service, resource):
        return f"arn:aws:{service}:{self.scope.region}:{self.scope.account}:{resource}"

    def logs(self):
        group = self._regional('logs', f"log-group:/aws/lambda/{self.log_prefix}*")
        return [group, f"{group}:*"]

    def identity_secret(self):
        return [self._regional('secretsmanager', f"secret:{self.scope.identity}-*")]

    @staticmethod
    def bucket(name):
        return f"arn:aws:s3:::{name}"

    def search(self, path):
        return self._regional('es', f"domain/{self.scope.search_domain}/{path}")


def _role_statements(arns: _Arns):
    """ What every role needs before its function can be created: its own log groups, and the ENI actions
        Lambda checks on the execution role of a VPC function (not resource-scopable). """
    return [
        _statement('InertStageLogsOwnLogGroupsOnly',
                   ['logs:CreateLogGroup', 'logs:CreateLogStream', 'logs:PutLogEvents'], arns.logs()),
        _statement('LambdaVpcEniRequiredAtCreate',
                   ['ec2:CreateNetworkInterface', 'ec2:DescribeNetworkInterfaces', 'ec2:DescribeSubnets',
                    'ec2:DeleteNetworkInterface', 'ec2:AssignPrivateIpAddresses', 'ec2:UnassignPrivateIpAddresses'],
                   '*'),
    ]


def _search_sid(scope: RuntimeScope):
    colour = scope.search_domain[len(f"os-{scope.env_name}-"):] \
        if scope.search_domain.startswith(f"os-{scope.env_name}-") else ''
    return f"Foursight{camelize(colour) if colour else ''}SearchRead"


def _api_handler_role_statements(arns: _Arns):
    """ The API handler's inline grants, in deployment order: signed-in UI load (identity, env and results,
        portal key, search, check-runner discovery, results index creation, check-queue lookup). """
    s = arns.scope
    return _role_statements(arns) + [
        _statement('FoursightOwnIdentityRead', ['secretsmanager:GetSecretValue'], arns.identity_secret()),
        _statement('FoursightEnvAndResultsList', ['s3:ListBucket'],
                   [arns.bucket(s.env_bucket), arns.bucket(s.results_bucket)]),
        _statement('FoursightEnvAndResultsRead', ['s3:GetObject'],
                   [arns.bucket(f"{s.env_bucket}/*"), arns.bucket(f"{s.results_bucket}/*")]),
        _statement('FoursightPortalAccessKeyRead', ['s3:GetObject'],
                   [arns.bucket(f"{s.system_bucket}/{PORTAL_ACCESS_KEY}")]),
        _statement(_search_sid(s), ['es:ESHttpGet', 'es:ESHttpHead', 'es:ESHttpPost'], [arns.search('*')]),
        _statement('FoursightInitFindCheckRunner', ['lambda:ListFunctions'], '*'),
        _statement('FoursightResultsIndexCreate', ['es:ESHttpPut'], [arns.search(s.results_bucket)]),
        _statement('FoursightCheckQueueRead', ['sqs:GetQueueUrl', 'sqs:GetQueueAttributes'], [_get_att(CHECK_QUEUE)]),
    ]


def _init_statements(arns: _Arns):
    """ What a check-runner or schedule function needs to start: its identity, check-runner discovery and
        the environment entries. """
    s = arns.scope
    return [
        _statement('FoursightOwnIdentityRead', ['secretsmanager:GetSecretValue'], arns.identity_secret()),
        _statement('FoursightInitFindCheckRunner', ['lambda:ListFunctions'], '*'),
        _statement('FoursightEnvList', ['s3:ListBucket'], [arns.bucket(s.env_bucket)]),
        _statement('FoursightEnvRead', ['s3:GetObject'], [arns.bucket(f"{s.env_bucket}/*")]),
    ]


def _attached_policies(arns: _Arns, schedule_roles):
    s = arns.scope
    queue = [_get_att(CHECK_QUEUE)]
    check_runner = [_get_att(CHECK_RUNNER)]
    api_handler = [
        _statement('FoursightKnownAccountsRead', ['s3:GetObject'],
                   [arns.bucket(f"{s.system_bucket}/{KNOWN_ACCOUNTS_KEY}")]),
        _statement('FoursightAccountAlias', ['iam:ListAccountAliases'], '*'),
        _statement('FoursightUiQueueCheck', ['sqs:SendMessage'], queue),
        _statement('FoursightUiInvokeCheckRunner', ['lambda:InvokeFunction'], check_runner),
    ]
    runner = _init_statements(arns) + [
        _statement('FoursightCheckQueueConsume',
                   ['sqs:ReceiveMessage', 'sqs:DeleteMessage', 'sqs:ChangeMessageVisibility', 'sqs:GetQueueUrl',
                    'sqs:GetQueueAttributes'], queue),
        _statement('FoursightInvokeCheckRunnerSelf', ['lambda:InvokeFunction'], check_runner),
        _statement('FoursightResultsList', ['s3:ListBucket'], [arns.bucket(s.results_bucket)]),
        _statement('FoursightResultsReadWrite', ['s3:GetObject', 's3:PutObject'],
                   [arns.bucket(f"{s.results_bucket}/*")]),
        _statement('FoursightPortalAccessKeyRead', ['s3:GetObject'],
                   [arns.bucket(f"{s.system_bucket}/{PORTAL_ACCESS_KEY}")]),
        _statement(_search_sid(s), ['es:ESHttpGet', 'es:ESHttpHead', 'es:ESHttpPost'], [arns.search('*')]),
        _statement('FoursightResultsIndexWrite', ['es:ESHttpPut'],
                   [arns.search(s.results_bucket), arns.search(f"{s.results_bucket}/*")]),
    ]
    schedule = _init_statements(arns) + [
        _statement('FoursightCheckQueueSend', ['sqs:GetQueueUrl', 'sqs:SendMessage'], queue),
        _statement('FoursightInvokeCheckRunner', ['lambda:InvokeFunction'], check_runner),
    ]

    def policy(name, roles, statements):
        return {'Properties': {'PolicyDocument': _document(statements), 'PolicyName': name,
                               'Roles': [{'Ref': r} for r in roles]},
                'Type': 'AWS::IAM::Policy'}

    return {
        API_HANDLER_RUNTIME_POLICY: policy(API_HANDLER_RUNTIME_POLICY, [API_HANDLER_ROLE], api_handler),
        CHECK_RUNNER_RUNTIME_POLICY: policy(CHECK_RUNNER_RUNTIME_POLICY, [CHECK_RUNNER_ROLE], runner),
        SCHEDULE_RUNTIME_POLICY: policy(SCHEDULE_RUNTIME_POLICY, sorted(schedule_roles), schedule),
    }


def _of_type(resources, resource_type):
    return {k: v for k, v in resources.items() if v.get('Type') == resource_type}


def _role_of(function):
    role = function.get('Properties', {}).get('Role')
    if isinstance(role, dict) and 'Fn::GetAtt' in role:
        return role['Fn::GetAtt'][0]
    return None


def _schedule_events(function):
    return {name: event for name, event in (function.get('Properties', {}).get('Events') or {}).items()
            if event.get('Type') == 'Schedule'}


def _apply_least_privilege(resources, scope: RuntimeScope, stack_name):
    functions = _of_type(resources, 'AWS::Serverless::Function')
    roles = _of_type(resources, 'AWS::IAM::Role')
    for required, kind in ((API_HANDLER, functions), (CHECK_RUNNER, functions),
                           (API_HANDLER_ROLE, roles), (CHECK_RUNNER_ROLE, roles)):
        if required not in kind:
            raise FoursightSrceRuntimeError(f"Chalice output has no {required}; refusing to scope Foursight IAM.")
    schedule_roles = {_role_of(f) for f in functions.values() if _schedule_events(f)}
    unclassified = set(roles) - schedule_roles - {API_HANDLER_ROLE, CHECK_RUNNER_ROLE}
    if unclassified or None in schedule_roles or schedule_roles & {API_HANDLER_ROLE, CHECK_RUNNER_ROLE}:
        raise FoursightSrceRuntimeError(
            f"Cannot tell which grants these Foursight roles need: {sorted(r for r in unclassified if r)}.")
    arns = _Arns(scope, generated_name_prefix(stack_name, list(functions) + list(roles)))
    for logical_id, role in roles.items():
        policies = role['Properties'].get('Policies') or []
        if len(policies) != 1:
            raise FoursightSrceRuntimeError(f"Expected one chalice policy on {logical_id}, found {len(policies)}.")
        statements = _api_handler_role_statements(arns) if logical_id == API_HANDLER_ROLE else _role_statements(arns)
        role['Properties']['Policies'] = [{'PolicyDocument': _document(statements),
                                           'PolicyName': policies[0]['PolicyName']}]
    resources.update(_attached_policies(arns, schedule_roles))


def apply_runtime_template(template, options: RuntimeOptions, *, stack_name, queue_name,
                           scope: Optional[RuntimeScope] = None):
    """ Apply ``options`` to a chalice SAM template (a dict), in place, and return it. """
    resources = template['Resources']
    added = []
    if options.managed_check_queue:
        added.append(CHECK_QUEUE)
    if options.least_privilege_iam:
        added += [API_HANDLER_RUNTIME_POLICY, CHECK_RUNNER_RUNTIME_POLICY, SCHEDULE_RUNTIME_POLICY]
    clash = [logical_id for logical_id in added if logical_id in resources]
    if clash:
        raise FoursightSrceRuntimeError(f"The packaged template already defines {clash}; a merge template"
                                        f" must not supply resources these Foursight settings own.")
    if options.managed_check_queue:
        resources[CHECK_QUEUE] = {
            'Properties': {'MessageRetentionPeriod': CHECK_QUEUE_MESSAGE_RETENTION, 'QueueName': queue_name,
                           'SqsManagedSseEnabled': True, 'VisibilityTimeout': CHECK_QUEUE_VISIBILITY_TIMEOUT},
            'Type': 'AWS::SQS::Queue',
        }
    if options.least_privilege_iam:
        if scope is None:
            raise FoursightSrceRuntimeError('Least-privilege Foursight IAM needs a resolved scope.')
        _apply_least_privilege(resources, scope, stack_name)
    if not options.schedules_enabled:
        for function in _of_type(resources, 'AWS::Serverless::Function').values():
            for event in _schedule_events(function).values():
                event.setdefault('Properties', {})['Enabled'] = False
    return template


def _load_sam(text):
    from chalice.package import YAMLTemplateSerializer  # chalice's loader understands short-form intrinsics
    return YAMLTemplateSerializer().load_template(text)


def apply_to_package(output_dir, options: RuntimeOptions, **kwargs) -> Optional[str]:
    """ Rewrite ``<output_dir>/sam.yaml`` with ``options``; do nothing at all when no option is set. """
    if not options.active:
        return None
    path = os.path.join(output_dir, 'sam.yaml')
    if not os.path.exists(path):
        # foursight_core ignores chalice's exit status, so a failed package shows up only as a missing file.
        raise FoursightSrceRuntimeError(f"No packaged template at {path}; chalice package did not complete.")
    with open(path) as fp:
        template = _load_sam(fp.read())
    apply_runtime_template(template, options, **kwargs)
    with open(path, 'w') as fp:
        fp.write(yaml.safe_dump(template, allow_unicode=True))
    return path


def summary(options: RuntimeOptions) -> List[str]:
    lines = []
    if options.managed_check_queue:
        lines.append('stack-managed check queue')
    if options.least_privilege_iam:
        lines.append('least-privilege roles with attached API/check-runner/schedule grants')
    if not options.schedules_enabled:
        lines.append('schedules DISABLED')
    return lines
