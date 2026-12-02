locals {
  iam_name_prefix = "c4-srce-sentieon-${var.env_name}"
  ssm_policy      = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_security_group" "license" {
  name        = var.security_group_name
  description = "allows access needed by Sentieon License Server"
  vpc_id      = var.compute_network.vpc_id

  dynamic "ingress" {
    for_each = merge(
      { (var.application_cidr) = "allows inbound traffic on tcp port 8990 from App VPC" },
      var.compute_network.cidr_block == null ? {} : {
        (var.compute_network.cidr_block) = "allows inbound tcp/8990 from Compute VPC license clients"
      },
    )
    content {
      description = ingress.value
      protocol    = "tcp"
      from_port   = 8990
      to_port     = 8990
      cidr_blocks = [ingress.key]
    }
  }

  egress {
    description = "allows outbound tcp/443 through the centrally managed SSM egress path"
    protocol    = "tcp"
    from_port   = 443
    to_port     = 443
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = var.tags
}

resource "aws_iam_role" "instance" {
  name = "${local.iam_name_prefix}-instance-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
  tags = var.tags
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.instance.name
  policy_arn = local.ssm_policy
}

resource "aws_iam_instance_profile" "instance" {
  name = "${local.iam_name_prefix}-instance-profile"
  role = aws_iam_role.instance.name
}

resource "aws_instance" "license" {
  ami                         = var.ami
  instance_type               = var.instance_type
  subnet_id                   = var.compute_network.private_subnet_ids[0]
  associate_public_ip_address = false
  vpc_security_group_ids      = [aws_security_group.license.id]
  iam_instance_profile        = aws_iam_instance_profile.instance.name
  root_block_device {
    encrypted             = true
    delete_on_termination = true
    volume_type           = "gp3"
    volume_size           = var.volume_size
  }
  user_data_base64 = base64encode(<<-SCRIPT
    #!/bin/bash -xe
    systemctl enable amazon-ssm-agent || true
    systemctl start amazon-ssm-agent || true
    mkdir -p /opt/sentieon/license
    chmod 0750 /opt/sentieon/license
  SCRIPT
  )
  depends_on = [aws_iam_role_policy_attachment.ssm]
  tags       = var.tags
}

output "private_ip" {
  value = aws_instance.license.private_ip
}
