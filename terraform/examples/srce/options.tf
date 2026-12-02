variable "deployment_paradigm" {
  type    = string
  default = "standalone"
}

variable "ecs_options" {
  type = object({
    backend_tls            = optional(bool)
    backend_tls_secret_arn = optional(string)
    bootstrap_closed       = optional(bool, false)
    staging_canary = optional(object({
      prefix_list_id = optional(string)
      source_cidrs   = optional(set(string), [])
    }))
    observability = optional(object({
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
    }), {})
  })
  default = {}
}

variable "codebuild_options" {
  type = object({
    github_builders    = optional(bool, true)
    portal_source_type = optional(string, "GITHUB")
    portal_repository  = optional(string, "https://github.com/dbmi-bgm/cgap-portal")
    portal_branch      = optional(string, "master")
    portal_build_image = optional(string, "aws/codebuild/standard:6.0")
    portal_dhi = optional(object({
      base_image              = string
      credentials_secret_name = string
    }))
  })
  default = {}
}

variable "redis_preferred_az" {
  type    = string
  default = null
}
