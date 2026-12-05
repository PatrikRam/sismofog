terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Configuración parcial: bucket y región se pasan en `terraform init
  # -backend-config=...` (ver cd.yml y README). En CI se usa -backend=false.
  backend "s3" {
    key          = "sismofog/terraform.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Proyecto  = var.proyecto
      ManagedBy = "terraform"
    }
  }
}
