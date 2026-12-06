data "aws_caller_identity" "actual" {}

locals {
  cuenta       = data.aws_caller_identity.actual.account_id
  bucket_state = "${var.proyecto}-tfstate-${local.cuenta}"
}

# ---------------------------------------------------------------------------
# Estado remoto de la capa AWS (infra/terraform). Bloqueo con use_lockfile,
# así que no hace falta tabla DynamoDB para locks.
# ---------------------------------------------------------------------------
resource "aws_s3_bucket" "tfstate" {
  bucket = local.bucket_state
  # Permite que destroy.sh borre el bucket aunque tenga versiones.
  force_destroy = true
}

resource "aws_s3_bucket_versioning" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  bucket                  = aws_s3_bucket.tfstate.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    id     = "limpiar-versiones-viejas"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

# Configuración privada que el pipeline descarga antes del apply (correo de
# alertas). Así el repo público no contiene datos personales ni hacen falta
# GitHub Secrets (que solo el dueño del repo puede crear).
resource "aws_s3_object" "tfvars" {
  bucket  = aws_s3_bucket.tfstate.id
  key     = "config/terraform.tfvars"
  content = "alert_email = \"${var.alert_email}\"\n"
}

# ---------------------------------------------------------------------------
# GitHub Actions -> AWS por OIDC (sin claves guardadas)
# ---------------------------------------------------------------------------
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "confianza_github" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Solo workflows que corren sobre main de ESTE repo (ni forks ni otras ramas).
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [for p in var.github_sub_prefixes : "${p}:ref:refs/heads/${var.github_branch}"]
    }
  }
}

resource "aws_iam_role" "github_actions" {
  name                 = "${var.proyecto}-github-actions"
  description          = "Rol que asume cd.yml por OIDC para desplegar SismoFog"
  assume_role_policy   = data.aws_iam_policy_document.confianza_github.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "despliegue" {
  # Estado remoto + config privada
  statement {
    sid       = "EstadoTerraform"
    actions   = ["s3:ListBucket", "s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = [aws_s3_bucket.tfstate.arn, "${aws_s3_bucket.tfstate.arn}/*"]
  }

  # Servicios de la capa serverless, limitados a recursos con prefijo sismofog
  statement {
    sid     = "ServiciosConPrefijo"
    actions = ["dynamodb:*", "lambda:*", "sns:*", "logs:*", "scheduler:*", "s3:*"]
    resources = [
      "arn:aws:dynamodb:${var.region}:${local.cuenta}:table/${var.proyecto}-*",
      "arn:aws:lambda:${var.region}:${local.cuenta}:function:${var.proyecto}-*",
      "arn:aws:sns:${var.region}:${local.cuenta}:${var.proyecto}-*",
      "arn:aws:logs:${var.region}:${local.cuenta}:log-group:/aws/lambda/${var.proyecto}-*",
      "arn:aws:logs:${var.region}:${local.cuenta}:log-group:/aws/apigateway/${var.proyecto}-*",
      "arn:aws:scheduler:${var.region}:${local.cuenta}:schedule/default/${var.proyecto}-*",
      "arn:aws:s3:::${var.proyecto}-reportes-*",
    ]
  }

  # Acciones de lectura/listado que no admiten ARN de recurso
  statement {
    sid = "LecturasGlobales"
    actions = [
      "logs:DescribeLogGroups",
      "logs:CreateLogDelivery",
      "logs:GetLogDelivery",
      "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery",
      "logs:ListLogDeliveries",
      "logs:PutResourcePolicy",
      "logs:DescribeResourcePolicies",
      "cloudwatch:PutMetricAlarm",
      "cloudwatch:DeleteAlarms",
      "cloudwatch:DescribeAlarms",
      "cloudwatch:ListTagsForResource",
      "cloudwatch:TagResource",
      "cloudwatch:UntagResource",
      "sns:ListTopics",
      "lambda:ListFunctions",
      "scheduler:ListSchedules",
      "dynamodb:ListTables",
      "sts:GetCallerIdentity",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "ApiGateway"
    actions   = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE", "apigateway:TagResource", "apigateway:UntagResource"]
    resources = ["arn:aws:apigateway:${var.region}::/*"]
  }

  # Roles de las Lambdas y del Scheduler: solo los que empiezan por sismofog-
  statement {
    sid = "RolesDeLaApp"
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:GetRole", "iam:UpdateRole",
      "iam:TagRole", "iam:UntagRole", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies",
      "iam:PutRolePolicy", "iam:GetRolePolicy", "iam:DeleteRolePolicy",
      "iam:AttachRolePolicy", "iam:DetachRolePolicy", "iam:ListInstanceProfilesForRole",
      "iam:UpdateAssumeRolePolicy",
    ]
    resources = ["arn:aws:iam::${local.cuenta}:role/${var.proyecto}-*"]
  }

  # El rol de despliegue no puede modificarse a sí mismo
  statement {
    sid       = "NoTocarRolDeDespliegue"
    effect    = "Deny"
    actions   = ["iam:*"]
    resources = [aws_iam_role.github_actions.arn]
  }

  statement {
    sid       = "PasarRolesALambdaYScheduler"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${local.cuenta}:role/${var.proyecto}-*"]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com", "scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "despliegue" {
  name   = "despliegue-sismofog"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.despliegue.json
}

# ---------------------------------------------------------------------------
# Presupuesto: avisa por correo antes de gastar los créditos
# ---------------------------------------------------------------------------
resource "aws_budgets_budget" "mensual" {
  name         = "${var.proyecto}-mensual"
  budget_type  = "COST"
  limit_amount = tostring(var.presupuesto_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Sin esto los créditos restan el gasto a 0 y las alertas nunca saltarían.
  cost_types {
    include_credit = false
    include_refund = false
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 20
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}
