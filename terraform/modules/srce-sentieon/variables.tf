variable "env_name" {
  type = string
  validation {
    condition     = length(var.env_name) <= 31 && can(regex("^[A-Za-z0-9-]+$", var.env_name))
    error_message = "The environment name must fit the SRCE Sentieon role and profile names."
  }
}

variable "compute_network" {
  type = object({
    vpc_id             = string
    cidr_block         = optional(string)
    private_subnet_ids = list(string)
  })
  validation {
    condition     = length(var.compute_network.private_subnet_ids) > 0
    error_message = "The IT-provided Compute VPC requires a private subnet."
  }
}

variable "application_cidr" {
  type = string
}

variable "ami" {
  description = "IT-issued, account-local SRCE AMI."
  type        = string
  validation {
    condition     = can(regex("^ami-([0-9a-f]{8}|[0-9a-f]{17})$", var.ami))
    error_message = "Supply the IT-issued AMI ID."
  }
}

variable "instance_type" {
  type    = string
  default = "t3.small"
}

variable "volume_size" {
  type    = number
  default = 20
}

variable "security_group_name" {
  description = "Existing security group name when adopting a CloudFormation deployment."
  type        = string
  default     = null
}

variable "tags" {
  type    = map(string)
  default = {}
}
