terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # El estado del bootstrap es local (terraform.tfstate en esta carpeta, ignorado
  # por git). Se aplica UNA sola vez a mano: crea lo que el pipeline necesita
  # para poder entrar a AWS y guardar su propio estado.
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Proyecto  = "sismofog"
      Capa      = "bootstrap"
      ManagedBy = "terraform"
    }
  }
}
