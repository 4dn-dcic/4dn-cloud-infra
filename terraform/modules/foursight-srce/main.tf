locals {
  queue_name = "${var.app_name}-${var.stage}-check_queue"
  role_names = var.runtime == null ? {} : merge(var.runtime.schedule_role_names, {
    api = var.runtime.api_role_name, runner = var.runtime.runner_role_name
  })

  nonpublic_ranges = [
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "224.0.0.0/4", "0.0.0.0/32", "fc00::/7", "fe80::/10", "ff00::/8",
    "::1/128", "::/128",
  ]
  invalid_api_cidrs = [for cidr in var.api_source_cidrs : cidr if !try(
    cidrhost(cidr, 0) == cidrhost("${split("/", cidr)[0]}/${strcontains(cidr, ":") ? 128 : 32}", 0) &&
    !anytrue([
      for blocked in local.nonpublic_ranges :
      cidrhost("${split("/", cidr)[0]}/${min(tonumber(split("/", cidr)[1]), tonumber(split("/", blocked)[1]))}", 0) ==
      cidrhost("${split("/", blocked)[0]}/${min(tonumber(split("/", cidr)[1]), tonumber(split("/", blocked)[1]))}", 0)
      if strcontains(cidr, ":") == strcontains(blocked, ":")
    ]), false
  )]

}

resource "aws_sqs_queue" "check" {
  count                      = var.managed_check_queue ? 1 : 0
  name                       = local.queue_name
  visibility_timeout_seconds = 900
  message_retention_seconds  = 3600
  sqs_managed_sse_enabled    = true
}

resource "aws_iam_role" "runtime" {
  for_each = local.role_names
  name     = each.value
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })

  lifecycle {
    precondition {
      condition     = var.managed_check_queue
      error_message = "Least-privilege Foursight requires the managed check queue."
    }
  }
}

resource "aws_iam_role_policy" "startup" {
  for_each = aws_iam_role.runtime
  name     = lookup(var.runtime.startup_policy_names, each.key, "DefaultRolePolicy")
  role     = each.value.name
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = concat(local.base_policy, each.key == "api" ? local.api_startup : [])
  })
}

resource "aws_iam_role_policy" "runtime" {
  for_each = aws_iam_role.runtime
  name     = each.key == "api" ? "FoursightApiHandlerRuntime125" : each.key == "runner" ? "FoursightCheckRunnerRuntime125" : "FoursightScheduleRuntime125"
  role     = each.value.name
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = each.key == "api" ? local.api_runtime : concat(local.initialize, each.key == "runner" ? local.runner_runtime : local.schedule_runtime)
  })
}

resource "aws_cloudwatch_event_rule" "schedule" {
  for_each            = var.schedules
  name                = each.value.rule_name
  description         = each.value.description
  schedule_expression = each.value.expression
  state               = var.schedules_enabled ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "schedule" {
  for_each  = var.schedules
  rule      = aws_cloudwatch_event_rule.schedule[each.key].name
  arn       = each.value.function_arn
  target_id = each.value.target_id
}

resource "aws_lambda_permission" "schedule" {
  for_each      = var.schedules
  statement_id  = each.value.permission_id
  action        = "lambda:InvokeFunction"
  function_name = each.value.function_arn
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.schedule[each.key].arn
}

output "check_queue_arn" {
  value = one(aws_sqs_queue.check[*].arn)
}

output "role_arns" {
  value = { for key, role in aws_iam_role.runtime : key => role.arn }
}

# The packaged API definition and the two stages must be deployed together. Supply this policy to
# the owner of the API definition as x-amazon-apigateway-policy so both stages use it.
output "api_source_policy" {
  value = length(var.api_source_cidrs) == 0 ? null : jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowInvoke"
        Effect    = "Allow"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
      },
      {
        Sid       = "DenyOutsideAllowedSourceCidrs"
        Effect    = "Deny"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
        Condition = { NotIpAddress = { "aws:SourceIp" = sort(var.api_source_cidrs) } }
      }
    ]
  })

  precondition {
    condition     = length(local.invalid_api_cidrs) == 0
    error_message = "API source CIDRs must be canonical public networks."
  }
}
