data "aws_caller_identity" "srce" {
  count = var.variant == "srce" ? 1 : 0
}

locals {
  srce_upload_role_name = "c4-srce-s3-upload-${var.env_name}"
  srce_upload_role_arn  = var.variant == "srce" ? "arn:aws:iam::${data.aws_caller_identity.srce[0].account_id}:role/${local.srce_upload_role_name}" : null
}

resource "aws_iam_role" "srce_upload" {
  count = var.variant == "srce" ? 1 : 0
  name  = local.srce_upload_role_name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { AWS = var.iam_ecs_assumed_role_arn }
    }]
  })
  tags = var.tags

  lifecycle {
    precondition {
      condition     = var.iam_ecs_assumed_role_arn != null && length(local.srce_upload_role_name) <= 64
      error_message = "SRCE uploads require the shared ECS role ARN and a valid upload role name."
    }
  }
}

resource "aws_iam_role_policy" "srce_upload" {
  count = var.variant == "srce" ? 1 : 0
  name  = "${var.env_name}-S3FileUploadAccess"
  role  = aws_iam_role.srce_upload[0].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"]
        Resource = "arn:aws:s3:::${aws_s3_bucket.this["files"].bucket}/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = "arn:aws:s3:::${aws_s3_bucket.this["files"].bucket}"
      },
      ], local.kms_key_enabled ? [{
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = aws_kms_key.s3[0].arn
    }] : [])
  })
}

output "srce_s3_upload_role_arn" {
  description = "SRCE upload role ARN for the portal identity configuration."
  value       = one(aws_iam_role.srce_upload[*].arn)
}
