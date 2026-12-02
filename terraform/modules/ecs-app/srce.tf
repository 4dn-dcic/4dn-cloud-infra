variable "srce" {
  description = "SRCE uses the generic ECS contract even for app_kind ff; network must be the Application VPC."
  type        = bool
  default     = false
}

variable "backend_tls" {
  description = "SRCE SMaHT ALB-to-portal TLS. Null selects TLS when a backend secret is supplied; false permits HTTP."
  type        = bool
  default     = null
}

variable "backend_tls_secret_arn" {
  description = "Existing backend certificate/key secret ARN, with no selector."
  type        = string
  default     = null
  validation {
    condition = var.backend_tls_secret_arn == null || can(regex(
      "^arn:aws(-[a-z]+)*:secretsmanager:[a-z]{2}(-[a-z]+)+-[0-9]:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+-[A-Za-z0-9]{6}$",
      var.backend_tls_secret_arn
    ))
    error_message = "Use a complete Secrets Manager ARN ending in its six-character suffix."
  }
}

variable "bootstrap_closed" {
  description = "SRCE blue/green keeps both ALBs, target groups, clusters, tasks and alarms but creates no listeners or services."
  type        = bool
  default     = false
}

variable "staging_canary" {
  description = "SRCE blue/green opens blue only. Supply exactly one ingress source."
  type = object({
    prefix_list_id = optional(string)
    source_cidrs   = optional(set(string), [])
  })
  default = null
  validation {
    condition = var.staging_canary == null ? true : (
      var.staging_canary.prefix_list_id != null ?
      can(regex("^pl-([0-9a-f]{8}|[0-9a-f]{17})$", var.staging_canary.prefix_list_id)) && length(var.staging_canary.source_cidrs) == 0 :
      length(var.staging_canary.source_cidrs) > 0 && alltrue([
        for cidr in var.staging_canary.source_cidrs :
        can(cidrhost(cidr, 0)) && try(tonumber(split("/", cidr)[1]) > 0, false)
      ])
    )
    error_message = "Supply one managed prefix list ID or nonempty routable CIDRs narrower than /0."
  }
}

variable "srce_observability" {
  description = "SRCE opt-in Falcon preparation and Splunk FireLens for selected task roles. Supply only image references and secret ARNs."
  type = object({
    roles = optional(set(string), ["portal", "indexer", "ingester", "deployment"])
    falcon = optional(object({
      cid_secret_arn = string
      sensor_image   = string
      entrypoint     = list(string)
      backend        = optional(string)
    }))
    splunk = optional(object({
      host             = string
      token_secret_arn = string
      image            = string
      index            = optional(string)
    }))
  })
  default = {}
  validation {
    condition = length(var.srce_observability.roles) > 0 && length(setsubtract(var.srce_observability.roles, [
      "portal", "indexer", "ingester", "deployment", "initial-deployment"
    ])) == 0
    error_message = "Observability roles must be drawn from the ECS task roles."
  }
  validation {
    condition = var.srce_observability.falcon == null ? true : (
      can(regex("^[A-Za-z0-9.:-]+/[a-z0-9._/-]+@sha256:[0-9a-f]{64}$", var.srce_observability.falcon.sensor_image)) &&
      can(regex("^arn:aws(-[a-z]+)*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+-[A-Za-z0-9]{6}$", var.srce_observability.falcon.cid_secret_arn)) &&
      length(var.srce_observability.falcon.entrypoint) > 0
    )
    error_message = "SRCE Falcon requires a digest-pinned image, complete CID secret ARN and loader entrypoint."
  }
  validation {
    condition = var.srce_observability.splunk == null ? true : (
      can(regex("^[A-Za-z0-9.:-]+/[a-z0-9._/-]+@sha256:[0-9a-f]{64}$", var.srce_observability.splunk.image)) &&
      can(regex("^arn:aws(-[a-z]+)*:secretsmanager:[a-z0-9-]+:[0-9]{12}:secret:[A-Za-z0-9/_+=.@-]+-[A-Za-z0-9]{6}$", var.srce_observability.splunk.token_secret_arn)) &&
      can(regex("^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+$", var.srce_observability.splunk.host)) &&
      (var.srce_observability.splunk.index == null || can(regex("^[a-z0-9_][a-z0-9_-]{0,79}$", var.srce_observability.splunk.index)))
    )
    error_message = "Splunk requires a digest-pinned image, complete HEC token ARN, bare hostname and an optional valid index."
  }
}

locals {
  backend_tls     = var.srce && coalesce(var.backend_tls, var.backend_tls_secret_arn != null)
  portal_port     = local.backend_tls ? 8443 : var.web_worker_port
  portal_protocol = local.backend_tls ? "HTTPS" : "HTTP"
  portal_tls_keys = ["NGINX_SSL_CERTIFICATE", "NGINX_SSL_CERTIFICATE_KEY"]

  canary         = var.staging_canary != null
  open_colors    = var.bootstrap_closed ? toset([]) : local.canary ? toset(["blue"]) : local.colors
  canary_sources = local.canary ? var.staging_canary.source_cidrs : toset([])

  nonpublic_ranges = [
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "224.0.0.0/4", "0.0.0.0/32", "fc00::/7", "fe80::/10", "ff00::/8",
    "::1/128", "::/128",
  ]
  invalid_canary_cidrs = [for cidr in local.canary_sources : cidr if !try(
    cidrhost(cidr, 0) == cidrhost("${split("/", cidr)[0]}/${strcontains(cidr, ":") ? 128 : 32}", 0) &&
    !anytrue([
      for blocked in local.nonpublic_ranges :
      cidrhost("${split("/", cidr)[0]}/${min(tonumber(split("/", cidr)[1]), tonumber(split("/", blocked)[1]))}", 0) ==
      cidrhost("${split("/", blocked)[0]}/${min(tonumber(split("/", cidr)[1]), tonumber(split("/", blocked)[1]))}", 0)
      if strcontains(cidr, ":") == strcontains(blocked, ":")
    ]), false
  )]
  lb_ingress = var.bootstrap_closed ? {} : { for port in [80, 443] : port => {
    ipv4        = local.canary ? [for cidr in local.canary_sources : cidr if !strcontains(cidr, ":")] : ["0.0.0.0/0"]
    ipv6        = [for cidr in local.canary_sources : cidr if strcontains(cidr, ":")]
    prefix_list = try(var.staging_canary.prefix_list_id, null)
  } }

  srce_falcon = var.srce_observability.falcon
  splunk      = var.srce_observability.splunk
  observes    = local.srce_falcon != null || local.splunk != null
  falcon = { for k, t in local.tasks : k => local.observes ? (
    local.srce_falcon != null && contains(var.srce_observability.roles, t.kind)
  ) : var.crowdstrike.enabled }
  firelens     = { for k, t in local.tasks : k => local.splunk != null && contains(var.srce_observability.roles, t.kind) }
  falcon_mount = var.crowdstrike.mount_path
  falcon_copy = join(" && ", [
    "chmod u+rwx ${local.falcon_mount}",
    "mkdir ${local.falcon_mount}/rootfs",
    "cp -r /bin /etc /lib64 /usr /entrypoint-ecs.sh ${local.falcon_mount}/rootfs",
    "chmod -R a=rX ${local.falcon_mount}",
  ])

  srce_secret_references = { for k, t in local.tasks : k => concat(
    t.kind == "portal" && local.backend_tls ? [
      for key in local.portal_tls_keys : { name = key, valueFrom = "${var.backend_tls_secret_arn}:${key}::" }
    ] : [],
    local.falcon[k] && local.srce_falcon != null ? [
      { name = "FALCONCTL_OPT_CID", valueFrom = local.srce_falcon.cid_secret_arn }
    ] : [],
  ) }
  splunk_log_options = { for k, t in local.tasks : k => local.firelens[k] ? {
    logDriver = "awsfirelens"
    options = merge({
      Name             = "splunk"
      Host             = local.splunk.host
      Port             = "443"
      tls              = "on"
      "tls.verify"     = "on"
      compress         = "gzip"
      event_sourcetype = "ecs:${var.app_kind}:${replace(t.kind, "-", "_")}_v1"
    }, local.splunk.index == null ? {} : { event_index = local.splunk.index })
    secretOptions = [{ name = "splunk_token", valueFrom = local.splunk.token_secret_arn }]
  } : null }
  falcon_sidecars = { for k, t in local.tasks : k => local.falcon[k] ? merge({
    name             = "falcon-container"
    essential        = false
    image            = local.srce_falcon == null ? var.crowdstrike.sensor_image : local.srce_falcon.sensor_image
    secrets          = [{ name = "FALCONCTL_OPT_FALCONCTL_CID", valueFrom = local.srce_falcon == null ? var.crowdstrike.cid_secret_arn : local.srce_falcon.cid_secret_arn }]
    mountPoints      = [{ sourceVolume = "crowdstrike-falcon-volume", containerPath = local.falcon_mount, readOnly = false }]
    logConfiguration = { logDriver = "awslogs", options = merge(local.log_options[k], { awslogs-stream-prefix = t.falcon_prefix }) }
    },
    { for key, value in { user = "0:0", entryPoint = ["/bin/bash", "-c", local.falcon_copy] } : key => value if local.srce_falcon != null },
    try(local.srce_falcon.backend, var.crowdstrike.backend) == null ? {} : {
      environment = [{ name = "FALCONCTL_OPT_BACKEND", value = local.srce_falcon == null ? var.crowdstrike.backend : local.srce_falcon.backend }]
    },
  ) : null }
  firelens_sidecars = { for k, t in local.tasks : k => local.firelens[k] ? {
    name                  = "splunk-firelens"
    essential             = true
    image                 = local.splunk.image
    user                  = "0"
    cpu                   = 128
    memoryReservation     = 256
    firelensConfiguration = { type = "fluentbit", options = { "enable-ecs-log-metadata" = "true" } }
    logConfiguration = { logDriver = "awslogs", options = merge(local.log_options[k], {
      awslogs-stream-prefix = "${trimsuffix(t.falcon_prefix, "-falcon")}-firelens"
    }) }
  } : null }
}
