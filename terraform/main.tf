# Optional: one EC2 VM that clones the repo and runs docker compose.
# terraform init && terraform apply -var="repo_url=https://github.com/<you>/job-assistant.git" -var="openai_api_key=sk-..."
# Then open http://<public_ip>:8501. Run `terraform destroy` after the demo.

terraform {
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

provider "aws" { region = var.region }

variable "region" { default = "us-east-1" }
variable "instance_type" { default = "t3.medium" }
variable "repo_url" { type = string }
variable "openai_api_key" {
  type      = string
  sensitive = true
}
variable "allowed_cidr" {
  description = "Who can open the app. Use your IP/32 for safety."
  default     = "0.0.0.0/0"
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
  vpc_security_group_ids = [aws_security_group.app.id]
  root_block_device { volume_size = 30 }

  # Note: the key ends up in instance user data. Fine for a class demo;
  # use AWS Secrets Manager for anything real.
  user_data = <<-EOF
    #!/bin/bash
    set -e
    apt-get update && apt-get install -y docker.io docker-compose-v2 git
    git clone ${var.repo_url} /opt/app && cd /opt/app
    cp .env.example .env
    sed -i "s|^OPENAI_API_KEY=.*|OPENAI_API_KEY=${var.openai_api_key}|" .env
    docker compose up -d --build
  EOF

  tags = { Name = "job-assistant" }
}

output "url" { value = "http://${aws_instance.app.public_ip}:8501" }
