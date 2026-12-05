# EventBridge Scheduler: disparos por horario (reporte diario y vigía).

locals {
  horarios = {
    reporte = {
      expresion = "cron(55 23 * * ? *)"
      zona      = "America/Lima"
    }
    vigia = {
      expresion = "rate(2 minutes)"
      zona      = "UTC"
    }
  }
}

data "aws_iam_policy_document" "confianza_scheduler" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.cuenta]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.proyecto}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.confianza_scheduler.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [for k in keys(local.horarios) : aws_lambda_function.fn[k].arn]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "invocar-lambdas"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

resource "aws_scheduler_schedule" "horario" {
  for_each = local.horarios
  name     = "${var.proyecto}-${each.key}"

  schedule_expression          = each.value.expresion
  schedule_expression_timezone = each.value.zona

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.fn[each.key].arn
    role_arn = aws_iam_role.scheduler.arn

    retry_policy {
      maximum_retry_attempts = 1
    }
  }
}
