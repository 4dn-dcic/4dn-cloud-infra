import pytest
from troposphere import Template

from src.constants import Settings
from src.names import Names
from src.part import C4Account, C4Tags
from src.parts.datastore import C4Datastore
from src.parts.srce_datastore import C4SRCEDatastore

ENV = 'smaht-test-srce'
SSE_C_ALLOWED = {
    'ServerSideEncryptionConfiguration': [{
        'ServerSideEncryptionByDefault': {'SSEAlgorithm': 'AES256'},
        'BucketKeyEnabled': False,
        'BlockedEncryptionTypes': {'EncryptionType': ['NONE']},
    }]
}


def _srce_buckets(synthesis_config, extra=None):
    synthesis_config(kind='smaht', deployment='blue/green', extra={Settings.ENV_NAME: ENV, **(extra or {})})
    part = C4SRCEDatastore(name=Names.srce_datastore_stack_name_object(ENV), tags=C4Tags(),
                           account=C4Account(account_number='123456789012', creds_file='/dev/null'))
    return _buckets(part.build_template(Template()).to_dict())


def _shared_buckets(synthesis_config, extra=None):
    from src.stacks.alpha_stacks import c4_ecs_stack_datastore
    synthesis_config(extra=extra)
    stack = c4_ecs_stack_datastore(C4Account(account_number='123456789012', creds_file='/dev/null'))
    return _buckets(stack.template.to_dict())


def _buckets(template):
    return {r['Properties']['BucketName']: r for r in template['Resources'].values() if r['Type'] == 'AWS::S3::Bucket'}


def _system(buckets):
    (name,) = [n for n in buckets if n.endswith('-application-system')]
    return name


def _without_system_encryption(buckets):
    system = _system(buckets)
    result = dict(buckets)
    result[system] = {**buckets[system], 'Properties': {k: v for k, v in buckets[system]['Properties'].items()
                                                        if k != 'BucketEncryption'}}
    return result


def test_srce_system_bucket_allows_sse_c_by_default(synthesis_config):
    buckets = _srce_buckets(synthesis_config)
    assert buckets[_system(buckets)]['Properties']['BucketEncryption'] == SSE_C_ALLOWED


def test_srce_default_changes_only_the_system_bucket_encryption(synthesis_config):
    on = _srce_buckets(synthesis_config)
    off = _srce_buckets(synthesis_config, {Settings.S3_SYSTEM_BUCKET_ALLOW_SSE_C: 'false'})
    assert 'BucketEncryption' not in off[_system(off)]['Properties']
    assert _without_system_encryption(on) == off
    # The KMS-encrypted application/Foursight buckets keep their aws:kms rule and gain nothing.
    for name, bucket in on.items():
        if name != _system(on):
            assert 'BlockedEncryptionTypes' not in str(bucket)


@pytest.mark.parametrize('value', ['true', 'True', ' TRUE '])
def test_srce_explicit_true_matches_default(synthesis_config, value):
    assert _srce_buckets(synthesis_config, {Settings.S3_SYSTEM_BUCKET_ALLOW_SSE_C: value}) == \
        _srce_buckets(synthesis_config)


def test_shared_datastore_is_unchanged_by_default(synthesis_config):
    buckets = _shared_buckets(synthesis_config)
    assert 'BucketEncryption' not in buckets[_system(buckets)]['Properties']


def test_shared_datastore_opt_in_changes_only_the_system_bucket(synthesis_config):
    off = _shared_buckets(synthesis_config)
    on = _shared_buckets(synthesis_config, {Settings.S3_SYSTEM_BUCKET_ALLOW_SSE_C: 'true'})
    assert on[_system(on)]['Properties']['BucketEncryption'] == SSE_C_ALLOWED
    assert _without_system_encryption(on) == off


@pytest.mark.parametrize('cls', [C4Datastore, C4SRCEDatastore])
def test_non_boolean_setting_is_rejected(synthesis_config, cls):
    synthesis_config(extra={Settings.S3_SYSTEM_BUCKET_ALLOW_SSE_C: 'maybe'})
    with pytest.raises(ValueError, match='must be true or false'):
        cls.system_bucket_allows_sse_c()


def test_kms_ref_and_explicit_encryption_are_exclusive(synthesis_config):
    synthesis_config(kind='smaht', deployment='blue/green', extra={Settings.ENV_NAME: ENV})
    part = C4SRCEDatastore(name=Names.srce_datastore_stack_name_object(ENV), tags=C4Tags(),
                           account=C4Account(account_number='123456789012', creds_file='/dev/null'))
    with pytest.raises(ValueError, match='not both'):
        part.build_s3_bucket('x-application-system', s3_encrypt_key_ref='key',
                             bucket_encryption=C4Datastore.build_system_bucket_sse_c_encryption())
