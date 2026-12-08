# Optional: one EC2 VM that clones the public repository and runs Docker Compose.
# Store a real model API key in AWS Secrets Manager; pass only its ARN here.
# Set allowed_cidr to the audience's IP/CIDR, then destroy after the demo.

terraform {
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

provider "aws" { region = var.region }

variable "region" { default = "us-east-1" }
variable "instance_type" { default = "t3.medium" }
variable "repo_url" {
  type    = string
  default = "https://github.com/ymciss0/AI_Dev_tools_EEL.git"
  validation {
    condition     = can(regex("^https://github\\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(\\.git)?$", var.repo_url))
    error_message = "repo_url must be a public HTTPS github.com repository URL."
  }
}
variable "repo_ref" {
  description = "Git branch or tag to deploy; select the FAISS Part C branch until merged."
  type        = string
  default     = "main"
  validation {
    condition     = can(regex("^[A-Za-z0-9._/-]+$", var.repo_ref))
    error_message = "repo_ref must be a branch or tag without shell metacharacters."
  }
}
variable "openai_secret_arn" {
  description = "Optional ARN of an existing Secrets Manager secret whose text is the API key."
  type        = string
  default     = ""
}
variable "allowed_cidr" {
  description = "Who can open the app, e.g. your public IP/32 or an agreed demo audience CIDR."
  type        = string
  validation {
    condition     = can(cidrnetmask(var.allowed_cidr))
    error_message = "allowed_cidr must be an IPv4 CIDR, e.g. 203.0.113.4/32."
  }
}

resource "aws_iam_role" "app" {
  name_prefix = "job-assistant-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "secret" {
  count = var.openai_secret_arn == "" ? 0 : 1
  name  = "read-api-key"
  role  = aws_iam_role.app.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = ["secretsmanager:GetSecretValue"]
      Resource = var.openai_secret_arn
    }]
  })
}

resource "aws_iam_instance_profile" "app" {
  name_prefix = "job-assistant-"
  role        = aws_iam_role.app.name
}

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_security_group" "app" {
  name_prefix = "job-assistant-"
  ingress {
    from_port   = 8501
    to_port     = 8501
    protocol    = "tcp"
    cidr_blocks = [var.allowed_cidr]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "app" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  associate_public_ip_address = true
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.app.name
  depends_on             = [aws_iam_role_policy.secret]
  root_block_device {
    volume_size           = 30
    encrypted             = true
    delete_on_termination = true
  }
  metadata_options { http_tokens = "required" }

  # Only the secret ARN enters user data. The key is fetched on the VM.
  user_data = <<-EOF
    #!/bin/bash
    set -e
    apt-get update && apt-get install -y docker.io docker-compose-v2 git awscli
    systemctl enable --now docker
    git clone ${var.repo_url} /opt/app && cd /opt/app
    git checkout ${var.repo_ref}
    printf 'LLM_PROVIDER=mock\nEMBED_PROVIDER=local\nRERANKER=local\n' > .env
    if [ -n '${var.openai_secret_arn}' ]; then
      for attempt in 1 2 3 4 5 6; do
        api_key="$(aws secretsmanager get-secret-value --secret-id '${var.openai_secret_arn}' --region '${var.region}' --query SecretString --output text)" && break
        sleep 10
      done
      test -n "$api_key"
      printf 'LLM_PROVIDER=openai\nEMBED_PROVIDER=local\nRERANKER=local\nOPENAI_API_KEY=%s\n' "$api_key" > .env
      unset api_key
    fi
    chmod 600 .env
    docker compose up -d --build
  EOF

  tags = { Name = "job-assistant" }
}

output "url" { value = "http://${aws_instance.app.public_ip}:8501" }
