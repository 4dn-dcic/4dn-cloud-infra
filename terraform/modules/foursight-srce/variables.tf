variable "app_name" {
  description = "Chalice app name used by Foursight to look up the queue."
  type        = string
}

variable "stage" {
  description = "Chalice stage used by Foursight to look up the queue."
  type        = string
}

variable "managed_check_queue" {
  type    = bool
  default = false
}

variable "runtime" {
  description = "Least-privilege role names and concrete, existing application resource identifiers. Null leaves role ownership external."
  type = object({
    api_role_name        = string
    runner_role_name     = string
    schedule_role_names  = optional(map(string), {})
    startup_policy_names = optional(map(string), {})
    log_group_prefix     = string
    env_name             = string
    identity             = string
    env_bucket           = string
    results_bucket       = string
    system_bucket        = string
    search_domain        = string
    check_runner_arn     = string
    account_id           = string
    region               = string
  })
  default = null
  validation {
    condition = var.runtime == null ? true : (
      length(setintersection(keys(var.runtime.schedule_role_names), ["api", "runner"])) == 0 &&
      length(distinct(concat(values(var.runtime.schedule_role_names), [var.runtime.api_role_name, var.runtime.runner_role_name]))) == length(var.runtime.schedule_role_names) + 2 &&
      alltrue([for value in [
        var.runtime.log_group_prefix, var.runtime.env_name, var.runtime.identity, var.runtime.env_bucket, var.runtime.results_bucket,
        var.runtime.system_bucket, var.runtime.search_domain,
      ] : can(regex("^[A-Za-z0-9/_+=.@-]+$", value))]) &&
      can(regex("^[0-9]{12}$", var.runtime.account_id)) && can(regex("^[a-z0-9-]+$", var.runtime.region)) &&
      can(regex("^arn:aws:lambda:${var.runtime.region}:${var.runtime.account_id}:function:[A-Za-z0-9_-]+$", var.runtime.check_runner_arn))
    )
    error_message = "Supply distinct role names, concrete scope without wildcards, and an unqualified check-runner ARN in the configured account and region."
  }
}

variable "schedules" {
  description = "Packaged schedule metadata with reviewed physical names if adopting existing rules, targets and Lambda permissions."
  type = map(object({
    rule_name     = string
    expression    = string
    description   = optional(string)
    function_arn  = string
    target_id     = string
    permission_id = string
  }))
  default = {}
}

variable "schedules_enabled" {
  type    = bool
  default = true
}

variable "api_source_cidrs" {
  description = "Public ingress CIDRs for the packaged REST API. An empty set leaves the API policy external."
  type        = set(string)
  default     = []
  validation {
    condition = alltrue([
      for cidr in var.api_source_cidrs : can(cidrhost(cidr, 0)) && try(tonumber(split("/", cidr)[1]) > 0, false)
    ])
    error_message = "Supply public source CIDRs narrower than /0."
  }
}
