data "aws_caller_identity" "actual" {}

locals {
  cuenta = data.aws_caller_identity.actual.account_id

  # Zona horaria de Perú (UTC-5, sin horario de verano). Las Lambdas la usan
  # para calcular el "día" de cada evento.
  tz_offset = "-5"

  api_key = var.api_key != "" ? var.api_key : random_password.api_key.result
}

resource "random_password" "api_key" {
  length  = 40
  special = false
}

# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------
resource "aws_dynamodb_table" "eventos" {
  name         = "${var.proyecto}-eventos"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "evento_id"

  attribute {
    name = "evento_id"
    type = "S"
  }
  attribute {
    name = "dia"
    type = "S"
  }
  attribute {
    name = "inicio"
    type = "S"
  }

  global_secondary_index {
    name            = "por_dia"
    projection_type = "ALL"

    key_schema {
      attribute_name = "dia"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "inicio"
      key_type       = "RANGE"
    }
  }

  deletion_protection_enabled = false
}

resource "aws_dynamodb_table" "nodos" {
  name         = "${var.proyecto}-nodos"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "nodo"

  attribute {
    name = "nodo"
    type = "S"
  }

  deletion_protection_enabled = false
}

resource "aws_s3_bucket" "reportes" {
  bucket = "${var.proyecto}-reportes-${local.cuenta}"
  # destrucción limpia: terraform destroy borra también los reportes
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "reportes" {
  bucket                  = aws_s3_bucket.reportes.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "reportes" {
  bucket = aws_s3_bucket.reportes.id
  rule {
    id     = "expirar-reportes"
    status = "Enabled"
    filter {}
    expiration {
      days = 90
    }
  }
}

# ---------------------------------------------------------------------------
# Notificaciones
# ---------------------------------------------------------------------------
resource "aws_sns_topic" "alertas" {
  name = "${var.proyecto}-alertas"
}

resource "aws_sns_topic_subscription" "correo" {
  count     = var.alert_email != "" ? 1 : 0
  topic_arn = aws_sns_topic.alertas.arn
  protocol  = "email"
  endpoint  = var.alert_email
}
