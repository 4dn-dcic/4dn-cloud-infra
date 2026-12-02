locals {
  # Keep these values unset when role ownership stays with the packaged stack.
  queue_arn         = one(aws_sqs_queue.check[*].arn)
  runner_arn        = try(var.runtime.check_runner_arn, null)
  region_account    = var.runtime == null ? null : "${var.runtime.region}:${var.runtime.account_id}"
  env_bucket        = var.runtime == null ? null : "arn:aws:s3:::${var.runtime.env_bucket}"
  results_bucket    = var.runtime == null ? null : "arn:aws:s3:::${var.runtime.results_bucket}"
  system_bucket     = var.runtime == null ? null : "arn:aws:s3:::${var.runtime.system_bucket}"
  search_domain     = var.runtime == null ? null : "arn:aws:es:${local.region_account}:domain/${var.runtime.search_domain}"
  search_color      = var.runtime == null ? "" : try(regex("^os-${var.runtime.env_name}-(.+)$", var.runtime.search_domain)[0], "")
  search_sid        = "Foursight${replace(title(replace(local.search_color, "-", " ")), " ", "")}SearchRead"
  results_index     = var.runtime == null ? null : "${local.search_domain}/${var.runtime.results_bucket}"
  identity_arn      = var.runtime == null ? null : "arn:aws:secretsmanager:${local.region_account}:secret:${var.runtime.identity}-*"
  portal_access_key = var.runtime == null ? null : "${local.system_bucket}/access_key_foursight"
  log_group         = var.runtime == null ? null : "arn:aws:logs:${local.region_account}:log-group:/aws/lambda/${var.runtime.log_group_prefix}*"
  log_groups        = var.runtime == null ? [] : [local.log_group, "${local.log_group}:*"]

  base_policy = var.runtime == null ? [] : [
    {
      Sid      = "InertStageLogsOwnLogGroupsOnly"
      Effect   = "Allow"
      Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = local.log_groups
    },
    {
      Sid      = "LambdaVpcEniRequiredAtCreate"
      Effect   = "Allow"
      Action   = ["ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DescribeSubnets", "ec2:DeleteNetworkInterface", "ec2:AssignPrivateIpAddresses", "ec2:UnassignPrivateIpAddresses"]
      Resource = ["*"]
    },
  ]

  api_startup = var.runtime == null ? [] : [
    {
      Sid      = "FoursightOwnIdentityRead"
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = [local.identity_arn]
    },
    {
      Sid      = "FoursightEnvAndResultsList"
      Effect   = "Allow"
      Action   = ["s3:ListBucket"]
      Resource = [local.env_bucket, local.results_bucket]
    },
    {
      Sid      = "FoursightEnvAndResultsRead"
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = ["${local.env_bucket}/*", "${local.results_bucket}/*"]
    },
    {
      Sid      = "FoursightPortalAccessKeyRead"
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = [local.portal_access_key]
    },
    {
      Sid      = local.search_sid
      Effect   = "Allow"
      Action   = ["es:ESHttpGet", "es:ESHttpHead", "es:ESHttpPost"]
      Resource = ["${local.search_domain}/*"]
    },
    {
      Sid      = "FoursightInitFindCheckRunner"
      Effect   = "Allow"
      Action   = ["lambda:ListFunctions"]
      Resource = ["*"]
    },
    {
      Sid      = "FoursightResultsIndexCreate"
      Effect   = "Allow"
      Action   = ["es:ESHttpPut"]
      Resource = [local.results_index]
    },
    {
      Sid      = "FoursightCheckQueueRead"
      Effect   = "Allow"
      Action   = ["sqs:GetQueueUrl", "sqs:GetQueueAttributes"]
      Resource = [local.queue_arn]
    },
  ]

  initialize = var.runtime == null ? [] : [
    {
      Sid      = "FoursightOwnIdentityRead"
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = [local.identity_arn]
    },
    {
      Sid      = "FoursightInitFindCheckRunner"
      Effect   = "Allow"
      Action   = ["lambda:ListFunctions"]
      Resource = ["*"]
    },
    {
      Sid      = "FoursightEnvList"
      Effect   = "Allow"
      Action   = ["s3:ListBucket"]
      Resource = [local.env_bucket]
    },
    {
      Sid      = "FoursightEnvRead"
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = ["${local.env_bucket}/*"]
    },
  ]

  api_runtime = var.runtime == null ? [] : [
    {
      Sid      = "FoursightKnownAccountsRead"
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = ["${local.system_bucket}/known_accounts"]
    },
    {
      Sid      = "FoursightAccountAlias"
      Effect   = "Allow"
      Action   = ["iam:ListAccountAliases"]
      Resource = ["*"]
    },
    {
      Sid      = "FoursightUiQueueCheck"
      Effect   = "Allow"
      Action   = ["sqs:SendMessage"]
      Resource = [local.queue_arn]
    },
    {
      Sid      = "FoursightUiInvokeCheckRunner"
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = [local.runner_arn]
    },
  ]

  runner_runtime = var.runtime == null ? [] : [
    {
      Sid      = "FoursightCheckQueueConsume"
      Effect   = "Allow"
      Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueUrl", "sqs:GetQueueAttributes"]
      Resource = [local.queue_arn]
    },
    {
      Sid      = "FoursightInvokeCheckRunnerSelf"
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = [local.runner_arn]
    },
    {
      Sid      = "FoursightResultsList"
      Effect   = "Allow"
      Action   = ["s3:ListBucket"]
      Resource = [local.results_bucket]
    },
    {
      Sid      = "FoursightResultsReadWrite"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject"]
      Resource = ["${local.results_bucket}/*"]
    },
    {
      Sid      = "FoursightPortalAccessKeyRead"
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = [local.portal_access_key]
    },
    {
      Sid      = local.search_sid
      Effect   = "Allow"
      Action   = ["es:ESHttpGet", "es:ESHttpHead", "es:ESHttpPost"]
      Resource = ["${local.search_domain}/*"]
    },
    {
      Sid      = "FoursightResultsIndexWrite"
      Effect   = "Allow"
      Action   = ["es:ESHttpPut"]
      Resource = [local.results_index, "${local.results_index}/*"]
    },
  ]

  schedule_runtime = var.runtime == null ? [] : [
    {
      Sid      = "FoursightCheckQueueSend"
      Effect   = "Allow"
      Action   = ["sqs:GetQueueUrl", "sqs:SendMessage"]
      Resource = [local.queue_arn]
    },
    {
      Sid      = "FoursightInvokeCheckRunner"
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = [local.runner_arn]
    },
  ]
}
