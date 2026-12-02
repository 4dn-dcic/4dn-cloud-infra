# This file contains constants mapping to the environment variables
# that contain the desired information. Setting any of these values
# in config.json will have the effect of setting the configuration
# option for the orchestration. The only options listed that are
# currently unavailable are: ES_MASTER_COUNT, ES_MASTER_TYPE

class Secrets:
    """ Secret values pulled from custom/secrets.json follow these identifiers """
    # Secrets (customarily held in environment variables by these names)
    AUTH0_DOMAIN = 'Auth0Domain'
    AUTH0_CLIENT = 'Auth0Client'
    AUTH0_SECRET = 'Auth0Secret'
    AUTH0_ALLOWED_CONNECTIONS = 'Auth0AllowedConnections'
    ENCODED_SECRET = 'ENCODED_SECRET'
    RECAPTCHA_KEY = 'reCaptchaKey'
    RECAPTCHA_SECRET = 'reCaptchaSecret'
    S3_ENCRYPT_KEY = 'S3_ENCRYPT_KEY'
    GITHUB_PERSONAL_ACCESS_TOKEN = 'GITHUB_PERSONAL_ACCESS_TOKEN'
    GA4_API_SECRET = 'GA4_API_SECRET'


class DeploymentParadigm:
    """ Application level deployment paradigm - either standalone or blue/green.
        blue/green is not supported by CGAP. standalone is supported by both.
    """
    STANDALONE = 'standalone'
    BLUE_GREEN = 'blue/green'
    BLUE = 'blue'
    GREEN = 'green'


class Settings:
    """ Config values pulled from custom/config.json follow these identifiers """

    # General constants

    ACCOUNT_NUMBER = 'account_number'
    DEPLOYING_IAM_USER = 'deploying_iam_user'
    ENV_NAME = 'ENCODED_ENV_NAME'  # probably should just be 'env.name'
    ADMIN_USERS = 'ENCODED_ADMIN_USERS'  # for customizing the user inserts
    DATA_SET = 'ENCODED_DATA_SET'  # to trigger custom insert load
    GLOBAL_ENV_BUCKET = 'GLOBAL_ENV_BUCKET'  # configure name of ecosystem bucket

    # We no longer use this setting. Now we do C4DatastoreExports.get_env_bucket()
    # GLOBAL_ENV_BUCKET = 'GLOBAL_ENV_BUCKET'
    IDENTITY = 'identity'  # XXX: import from dcicutils  -- change in progress to put it on health page
    BLUE_IDENTITY = 'blue.identity'
    GREEN_IDENTITY = 'green.identity'
    S3_BUCKET_ORG = 's3.bucket.org'  # was 'ENCODED_S3_BUCKET_ORG'
    S3_BUCKET_ECOSYSTEM = 's3.bucket.ecosystem'
    S3_BUCKET_ENCRYPTION = 's3.bucket.encryption'
    # Whether the application system bucket accepts SSE-C writes (strict boolean). The portal/Foursight access-key
    # contract (load-access-keys, s3Utils.get_key) stores objects there with SSE-C, which S3 now blocks by default for
    # new buckets. Default: off for the shared datastore, on for SRCE (C4SRCEDatastore).
    S3_SYSTEM_BUCKET_ALLOW_SSE_C = 's3.bucket.system.allow_sse_c'

    APP_KIND = 'app.kind'
    APP_DEPLOYMENT = 'app.deploy'

    # Network options
    SUBNET_PAIR_COUNT = 'subnet.pair_count'

    # ACM certificate ARN for the portal load balancer (SEC-5). When set, the ALB gets an HTTPS:443
    # listener (with a modern SslPolicy) and HTTP:80 redirects to it; the portal URL is emitted as
    # https://. When unset, the ALB keeps the plain HTTP:80 listener (unchanged behavior).
    ECS_LB_CERTIFICATE_ARN = 'ecs.lb_certificate_arn'

    # SRCE blue/green only: create the permanent clusters, ALBs, target groups and (inert) task
    # definitions with the ALB security group's ingress closed and NO listeners or ECS services, so
    # the ALB DNS names exist (e.g. to request hostnames/certificates) before anything can serve or
    # start tasks. Strict boolean; unset/false keeps the normal stack. See docs/source/deploy_srce.rst.
    ECS_BOOTSTRAP_CLOSED = 'ecs.bootstrap_closed'

    # SRCE blue/green only: the staging-first canary. Strict boolean; true opens blue (staging) alone,
    # with explicit minimal service counts, while green (data) stays closed, and admits the ALB only
    # from exactly one source: a managed prefix list id (e.g. the institution's VPN egress list) or a
    # list of public CIDRs. Unset/false keeps the closed or normal stack. See docs/source/deploy_srce.rst.
    ECS_STAGING_CANARY = 'ecs.staging_canary'
    ECS_STAGING_CANARY_SOURCE_PREFIX_LIST = 'ecs.staging_canary_source_prefix_list'
    ECS_STAGING_CANARY_SOURCE_CIDRS = 'ecs.staging_canary_source_cidrs'

    # SRCE + SMaHT portal only: re-encrypt the ALB -> portal hop. ecs.backend_tls_secret_arn is the
    # complete ARN (with AWS's 6-character suffix) of an existing Secrets Manager JSON secret holding
    # NGINX_SSL_CERTIFICATE and NGINX_SSL_CERTIFICATE_KEY. Backend TLS is on by default when that
    # secret and ecs.lb_certificate_arn are both set; ecs.backend_tls (strict boolean) forces it on
    # (rejecting missing inputs) or off (the HTTP-backend fallback). See docs/source/deploy_srce.rst.
    ECS_BACKEND_TLS = 'ecs.backend_tls'
    ECS_BACKEND_TLS_SECRET_ARN = 'ecs.backend_tls_secret_arn'

    # Application VPC (ECS portal + foursight) — used in SRCE deployments
    VPC_ID = 'vpc.id'
    VPC_CIDR = 'vpc.cidr'
    PUBLIC_SUBNETS = 'public.subnets'
    PRIVATE_SUBNETS = 'private.subnets'

    # Database VPC (RDS, OpenSearch, Redis) — used in SRCE deployments
    DB_VPC_ID = 'db.vpc.id'
    DB_VPC_CIDR = 'db.vpc.cidr'
    DB_PRIVATE_SUBNETS = 'db.private.subnets'

    # Compute VPC (Sentieon, JupyterHub, Higlass) — used in SRCE deployments
    COMPUTE_VPC_ID = 'compute.vpc.id'
    COMPUTE_VPC_CIDR = 'compute.vpc.cidr'
    COMPUTE_PRIVATE_SUBNETS = 'compute.private.subnets'

    # RDS Configuration Options
    RDS_INSTANCE_SIZE = 'rds.instance_size'
    RDS_STORAGE_SIZE = 'rds.storage_size'
    RDS_STORAGE_TYPE = 'rds.storage_type'
    RDS_DB_NAME = 'rds.db_name'              # parameter default if empty or missing = "ebdb"
    RDS_DB_PORT = 'rds.db_port'              # parameter default if empty or missing = "5432"
    RDS_DB_USERNAME = 'rds.db_username'
    RDS_AZ = 'rds.az'                        # TODO: Ignored for now. Always defaults to "us-east-1"
    RDS_POSTGRES_VERSION = 'rds.postgres_version'
    RDS_NAME = 'rds.name'  # can be used to configure name of RDS instance, foursight must know it - Will Nov 2 2021
    # Both DeletionPolicy and UpdateReplacePolicy of the RDS instance (Delete, Retain or Snapshot) and of
    # every OpenSearch domain (Delete or Retain). Unset leaves the attributes off (CloudFormation defaults).
    RDS_RETENTION_POLICY = 'rds.retention_policy'
    ES_RETENTION_POLICY = 'elasticsearch.retention_policy'
    # Delete or Retain, for every datastore S3 bucket and their S3 encryption key, likewise both attributes.
    S3_RETENTION_POLICY = 's3.retention_policy'
    # Private subnet (letter of the network stack's PrivateSubnet<X> exports) for the OpenSearch
    # domain(s). Default A; for an IT-provided VPC whose first subnet is in an AZ OpenSearch does not offer.
    ES_PRIVATE_SUBNET = 'elasticsearch.private_subnet'

    # ES Configuration Options
    ES_MASTER_COUNT = 'elasticsearch.master_node_count'
    ES_MASTER_TYPE = 'elasticsearch.master_node_type'
    ES_DATA_COUNT = 'elasticsearch.data_node_count'
    ES_DATA_TYPE = 'elasticsearch.data_node_type'
    ES_VOLUME_SIZE = 'elasticsearch.volume_size'

    # Redis Configuration Options
    REDIS_ENABLED = 'redis.enabled'
    REDIS_ENGINE_VERSION = 'redis.version'
    REDIS_NODE_COUNT = 'redis.node_count'
    REDIS_NODE_TYPE = 'redis.node_type'
    # Availability Zone for the (single-node) replication group's primary. Unset lets ElastiCache choose
    # within the subnet group; set it when one of the subnets is in an AZ that offers no cache node type.
    REDIS_PREFERRED_AZ = 'redis.preferred_az'

    # ECS Configuration Options
    ECS_IMAGE_TAG = 'ecs.image_tag'
    ECS_WSGI_COUNT = 'ecs.wsgi.count'
    ECS_WSGI_CPU = 'ecs.wsgi.cpu'
    ECS_WSGI_MEMORY = 'ecs.wsgi.memory'
    ECS_INDEXER_COUNT = 'ecs.indexer.count'
    ECS_INDEXER_CPU = 'ecs.indexer.cpu'
    ECS_INDEXER_MEMORY = 'ecs.indexer.memory'
    ECS_INGESTER_COUNT = 'ecs.ingester.count'
    ECS_INGESTER_CPU = 'ecs.ingester.cpu'
    ECS_INGESTER_MEMORY = 'ecs.ingester.memory'
    ECS_DEPLOYMENT_CPU = 'ecs.deployment.cpu'
    ECS_DEPLOYMENT_MEMORY = 'ecs.deployment.memory'
    ECS_INITIAL_DEPLOYMENT_CPU = 'ecs.initial_deployment.cpu'
    ECS_INITIAL_DEPLOYMENT_MEMORY = 'ecs.initial_deployment.memory'

    # Crowdstrike Falcon container sensor (sidecar) support for ECS tasks. Off by default so
    # existing deployments are unchanged (see docs/source/crowdstrike.rst). When enabled, every
    # ECS task definition gains a non-essential 'falcon-container' sidecar that prepares a shared
    # 'crowdstrike-falcon-volume'; the application container mounts that volume read-only, depends
    # on the sidecar completing successfully, has the Falcon CID injected from Secrets Manager, and
    # is wrapped by the CrowdStrike loader entrypoint.
    CROWDSTRIKE_ENABLED = 'crowdstrike.enabled'                    # bool, default false
    # Omit the legacy human-access <App>DevRole (account-root trust) and its ECSDevUserRole output
    # from the IAM stack. Off by default so existing IAM stacks are unchanged; nothing imports the
    # export. The runtime roles, instance profile and S3 federator user are always built.
    IAM_OMIT_DEV_ROLE = 'iam.omit_dev_role'                        # bool, default false
    # REQUIRED when crowdstrike.enabled is true: the CrowdStrike loader entrypoint the application
    # container must run, as a JSON list or comma-separated string. This is a vendor/image-specific
    # contract (from the falcon-sensor image config / CrowdStrike PDF) and MUST be supplied by the
    # operator -- there is deliberately no default, because setting the wrong entrypoint yields a
    # task definition that validates but never runs the application. See docs/source/crowdstrike.rst.
    CROWDSTRIKE_ENTRYPOINT = 'crowdstrike.entrypoint'
    CROWDSTRIKE_MOUNT_PATH = 'crowdstrike.mount_path'             # default /tmp/CrowdStrike
    CROWDSTRIKE_SENSOR_IMAGE_TAG = 'crowdstrike.sensor_image_tag'  # default latest
    CROWDSTRIKE_BACKEND = 'crowdstrike.backend'                    # FALCONCTL_OPT_BACKEND, default bpf

    # SRCE ECS observability parity (SRCEObservabilityMixin; docs/source/crowdstrike.rst). Off unless set,
    # and read only by the SRCE ECS stacks, so every other template is unchanged.
    # An existing Secrets Manager secret holding the Falcon CID. Setting it turns on the Falcon sidecar
    # with the dev-verified startup contract, sourcing the CID from this ARN rather than the AppConfig
    # export -- so it needs neither crowdstrike.enabled nor the AppConfig stack.
    CROWDSTRIKE_CID_SECRET_ARN = 'crowdstrike.cid_secret_arn'
    # Required with crowdstrike.cid_secret_arn: the sensor image digest (sha256:...) in this account's
    # falcon-sensor ECR repository (the ECR stack's FalconSensorURL export). Replaces the moving tag.
    CROWDSTRIKE_SENSOR_IMAGE_DIGEST = 'crowdstrike.sensor_image_digest'
    # FireLens (Fluent Bit) sidecar shipping the application containers' logs to a Splunk HEC endpoint.
    SPLUNK_ENABLED = 'splunk.enabled'                              # strict bool, default false
    SPLUNK_HEC_HOST = 'splunk.hec_host'                            # HEC hostname; HTTPS on 443, verified
    SPLUNK_HEC_TOKEN_SECRET_ARN = 'splunk.hec_token_secret_arn'    # existing secret holding the HEC token
    SPLUNK_EVENT_INDEX = 'splunk.event_index'                      # optional; unset = the token's default index
    SPLUNK_FIRELENS_IMAGE = 'splunk.firelens_image'                # aws-for-fluent-bit image, pinned @sha256
    # Task roles the parity sidecars are added to: a list from portal, indexer, ingester, deployment and
    # initial-deployment. Default: every role except initial-deployment (dev's active workloads).
    ECS_OBSERVABILITY_ROLES = 'ecs.observability_roles'

    # Fourfront Specific Options
    FOURFRONT_VPC = 'fourfront.vpc'
    FOURFRONT_VPC_CIDR = 'fourfront.vpc.cidr'
    FOURFRONT_PRIMARY_SUBNET = 'fourfront.vpc.subnet_a'
    FOURFRONT_SECONDARY_SUBNET = 'fourfront.vpc.subnet_b'
    FOURFRONT_RDS_SECURITY_GROUP = 'fourfront.rds.sg'
    FOURFRONT_HTTPS_SECURITY_GROUP = 'fourfront.https.sg'

    # Foursight options
    FOURSIGHT_ES_URL = 'foursight.es_url'
    FOURSIGHT_APP_VERSION_BUCKET = 'foursight.application_version_bucket'
    FOURSIGHT_CHECK_RUNNER = 'foursight.check_runner'  # for use with FF
    FOURSIGHT_APP_NAME = 'foursight.app_name'  # so can be different from ENV_NAME
    # Opt-in (foursight-srce only): public CIDRs allowed to invoke the Foursight API; see
    # src/foursight_api_policy.py. Unset leaves the API unrestricted, as before.
    FOURSIGHT_API_SOURCE_CIDRS = 'foursight.api_source_cidrs'
    # Opt-in (foursight-srce only), see src/foursight_srce_runtime.py. Unset leaves chalice's output as is.
    FOURSIGHT_MANAGED_CHECK_QUEUE = 'foursight.managed_check_queue'  # bool, default false
    FOURSIGHT_LEAST_PRIVILEGE_IAM = 'foursight.least_privilege_iam'  # bool, default false; needs the queue
    FOURSIGHT_SCHEDULES_ENABLED = 'foursight.schedules_enabled'      # bool, default true

    # Sentieon Options
    SENTIEON_SSH_KEY = 'sentieon.ssh_key'
    # AMI the SRCE Sentieon license server boots from. Required (no default) for the SRCE stack:
    # the hardened image is supplied per account by the institution's IT/security team, so there is
    # no image this repository could correctly guess. See C4SRCESentieonSupport.
    SENTIEON_AMI_ID = 'sentieon.ami_id'
    # Instance type for the SRCE Sentieon license server. The AMI is operator-supplied, so the
    # instance family it can boot on is too; defaults to the Nitro-based equivalent of the t2.nano
    # Sentieon documents, since a current hardened AMI generally requires Nitro.
    SENTIEON_INSTANCE_TYPE = 'sentieon.instance_type'
    # Size (GiB) of the SRCE Sentieon license server's encrypted root volume.
    SENTIEON_VOLUME_SIZE = 'sentieon.volume_size'

    # JH Options
    JH_SSH_KEY = 'jupyterhub.ssh_key'
    JH_INSTANCE_SIZE = 'jupyterhub.instance_size'

    # Higlass Options
    HIGLASS_SSH_KEY = 'higlass.ssh_key'
    HIGLASS_INSTANCE_SIZE = 'higlass.instance_size'

    # Secure AMI
    HMS_SECURE_AMI = 'hms.secure_ami'

    # S3 KMS ServerSide Encryption Key
    S3_ENCRYPT_KEY_ID = 's3.encrypt_key_id'

    # CodeBuild options
    CODEBUILD_GITHUB_REPOSITORY_URL = 'codebuild.repo_url'  # url to github source repository
    CODEBUILD_DEPLOY_BRANCH = 'codebuild.build_branch'
    CODEBUILD_REPO_NAME = 'codebuild.repo_name'  # name of ECR repo
    # Source provider for the portal build project(s) only: GITHUB (default) or GITLAB_SELF_MANAGED. A GitLab
    # project authenticates through the account's CodeBuild GITLAB_SELF_MANAGED source credential (a
    # CodeConnections connection), so it carries no per-project auth. Pipeline/Tibanna builders are unchanged.
    CODEBUILD_PORTAL_SOURCE_TYPE = 'codebuild.portal_source_type'
    CODEBUILD_PORTAL_BUILD_IMAGE = 'codebuild.portal_build_image'  # default: the shared BUILD_IMAGE
    CODEBUILD_GITHUB_BUILDERS = 'codebuild.github_builders'  # bool, default true; see C4CodeBuild
    # Docker Hardened Images (dhi.io) build credentials for the portal image: the Secrets Manager secret
    # name (JSON keys username/token) mapped to DHI_USERNAME/DHI_TOKEN, and the pinned DHI_BASE_IMAGE.
    # Set both or neither; unset leaves every CodeBuild template unchanged.
    CODEBUILD_DHI_CREDENTIALS_SECRET = 'codebuild.dhi_credentials_secret'
    CODEBUILD_DHI_BASE_IMAGE = 'codebuild.dhi_base_image'


# dmichaels/2022-06-06: Factored out from base.py.
COMMON_STACK_PREFIX = "c4-"
COMMON_STACK_PREFIX_CAMEL_CASE = "C4"


class C4AppConfigBase:
    """ Factored out similar to Datastore for GAC name resolution """
    STACK_NAME_TOKEN = 'appconfig'
    STACK_TITLE_TOKEN = 'AppConfig'


# dmichaels/2022-06-06: Factored out from datastore.py.
class C4DatastoreBase:
    """
    Factored out of C4Datastore to generate names before orchestration (e.g. init-custom-dir).
    """
    STACK_NAME_TOKEN = "datastore"
    STACK_TITLE_TOKEN = "Datastore"
    APPLICATION_CONFIGURATION_SECRET_NAME_SUFFIX = 'ApplicationConfiguration'
    RDS_SECRET_NAME_SUFFIX = 'RDSSecret'  # Used as logical id suffix in resource names

    DEFAULT_RDS_DB_NAME = 'ebdb'
    DEFAULT_RDS_DB_PORT = '5432'
    DEFAULT_RDS_DB_USERNAME = 'postgresql'
    DEFAULT_RDS_AZ = 'us-east-1a'
    DEFAULT_RDS_STORAGE_SIZE = 30
    DEFAULT_RDS_INSTANCE_SIZE = 'db.t4g.medium'
    DEFAULT_RDS_STORAGE_TYPE = 'gp3'
    DEFAULT_RDS_POSTGRES_VERSION = '14.4'


class C4SRCEDatastoreBase(C4DatastoreBase):
    """
    SRCE variant of C4DatastoreBase. Used to generate SRCE datastore names before orchestration
    (e.g. setup-remaining-secrets).

    The fresh SMaHT SRCE deployment is orchestrated on PostgreSQL 17.6; the standard/Fourfront
    datastores keep C4DatastoreBase.DEFAULT_RDS_POSTGRES_VERSION unchanged so no existing RDS
    instance is offered a major-version upgrade. Override per deployment with
    rds.postgres_version, which drives both the engine version and the parameter-group family.
    """
    STACK_NAME_TOKEN = 'srce-datastore'
    STACK_TITLE_TOKEN = 'SRCEDatastore'
    S3_UPLOAD_ROLE_PREFIX = 'c4-srce-s3-upload-'
    DEFAULT_RDS_POSTGRES_VERSION = '17.6'


class C4SRCESentieonBase:
    STACK_NAME_TOKEN = 'srce-sentieon'
    STACK_TITLE_TOKEN = 'SRCESentieon'
    IAM_RESOURCE_PREFIX = 'c4-srce-sentieon-'


# dmichaels/2022-06-22: Factored out from C4IAM in iam.py.
class C4IAMBase:
    """
    Factored out of C4IAM to generate names before orchestration (e.g. the setup-remaining-secrets command).
    """
    STACK_NAME_TOKEN = "iam"
    STACK_TITLE_TOKEN = "IAM"
    SHARING = 'ecosystem'


# dmichaels/2022-07-05: Factored out from sentieon.py.
class C4SentieonSupportBase:
    STACK_NAME_TOKEN = 'sentieon'
    STACK_TITLE_TOKEN = 'Sentieon'


# dmichaels/2022-07-06: Factored out from network.py.
class C4NetworkBase:
    STACK_NAME_TOKEN = 'network'
    STACK_TITLE_TOKEN = 'Network'


class EC2Constants:
    DEFAULT_AMI_IMAGE = "ami-087c17d1fe0178315"
