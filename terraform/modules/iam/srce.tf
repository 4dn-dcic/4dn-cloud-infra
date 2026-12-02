variable "omit_dev_role" {
  description = "Omit the legacy human-access role and its policies."
  type        = bool
  default     = false
}

variable "srce_upload_environments" {
  description = "SRCE SMaHT environments whose upload roles this shared ECS role may assume."
  type        = set(string)
  default     = []
  validation {
    condition = alltrue([
      for env in var.srce_upload_environments : length(env) <= 46 && can(regex("^[a-z0-9-]+-srce$", env))
    ])
    error_message = "Supply SRCE environment names that yield valid upload role names."
  }
}

resource "aws_iam_role_policy" "srce_upload_assume" {
  for_each = var.srce_upload_environments
  name     = "${each.key}-AssumeSRCEFileUploadRole"
  role     = aws_iam_role.ecs.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "sts:AssumeRole"
      Resource = "arn:aws:iam::${local.account_id}:role/c4-srce-s3-upload-${each.key}"
    }]
  })

  lifecycle {
    precondition {
      condition     = var.app_kind == "smaht"
      error_message = "SRCE upload roles are supported for SMaHT only."
    }
  }
}
