# Cuatro Lambdas (código de la Persona 3 en cloud/lambdas/<nombre>/handler.py).
# Cada una tiene su propio rol IAM con permisos mínimos (contrato del README de
# cloud/lambdas).

locals {
  indice_dia = "${aws_dynamodb_table.eventos.arn}/index/por_dia"

  lambdas = {
    ingesta = {
      descripcion = "POST /eventos y POST /heartbeat desde el nodo Fog"
      timeout     = 10
      env = {
        TABLA_EVENTOS = aws_dynamodb_table.eventos.name
        TABLA_NODOS   = aws_dynamodb_table.nodos.name
        SNS_TOPIC_ARN = aws_sns_topic.alertas.arn
        API_KEY       = local.api_key
      }
      permisos = [
        {
          actions   = ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:UpdateItem"]
          resources = [aws_dynamodb_table.eventos.arn]
        },
        {
          actions   = ["dynamodb:UpdateItem"]
          resources = [aws_dynamodb_table.nodos.arn]
        },
        {
          actions   = ["sns:Publish"]
          resources = [aws_sns_topic.alertas.arn]
        },
      ]
    }

    consulta = {
      descripcion = "GET /eventos?dia=AAAA-MM-DD"
      timeout     = 10
      env = {
        TABLA_EVENTOS = aws_dynamodb_table.eventos.name
        API_KEY       = local.api_key
        INDICE_DIA    = "por_dia"
      }
      permisos = [
        {
          actions   = ["dynamodb:Query"]
          resources = [local.indice_dia]
        },
      ]
    }

    reporte = {
      descripcion = "Reporte HTML diario en S3 (EventBridge 23:55 Lima)"
      timeout     = 60
      env = {
        TABLA_EVENTOS   = aws_dynamodb_table.eventos.name
        BUCKET_REPORTES = aws_s3_bucket.reportes.id
        INDICE_DIA      = "por_dia"
      }
      permisos = [
        {
          actions   = ["dynamodb:Query"]
          resources = [local.indice_dia]
        },
        {
          actions   = ["s3:PutObject"]
          resources = ["${aws_s3_bucket.reportes.arn}/*"]
        },
      ]
    }

    vigia = {
      descripcion = "Marca nodos Fog caídos (EventBridge cada 2 min)"
      timeout     = 30
      env = {
        TABLA_NODOS           = aws_dynamodb_table.nodos.name
        SNS_TOPIC_ARN         = aws_sns_topic.alertas.arn
        MINUTOS_SIN_HEARTBEAT = tostring(var.minutos_sin_heartbeat)
      }
      permisos = [
        {
          actions   = ["dynamodb:Scan", "dynamodb:UpdateItem"]
          resources = [aws_dynamodb_table.nodos.arn]
        },
        {
          actions   = ["sns:Publish"]
          resources = [aws_sns_topic.alertas.arn]
        },
      ]
    }
  }
}

data "archive_file" "lambda" {
  for_each    = local.lambdas
  type        = "zip"
  source_dir  = "${path.module}/${var.lambdas_dir}/${each.key}"
  output_path = "${path.module}/.build/${each.key}.zip"
  excludes    = ["__pycache__", "tests"]
}

data "aws_iam_policy_document" "confianza_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  for_each           = local.lambdas
  name               = "${var.proyecto}-lambda-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.confianza_lambda.json
}

data "aws_iam_policy_document" "lambda" {
  for_each = local.lambdas

  # Logs solo en su propio log group (equivale a AWSLambdaBasicExecutionRole, pero acotado)
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.lambda[each.key].arn}:*"]
  }

  dynamic "statement" {
    for_each = each.value.permisos
    content {
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role_policy" "lambda" {
  for_each = local.lambdas
  name     = "minimo-privilegio"
  role     = aws_iam_role.lambda[each.key].id
  policy   = data.aws_iam_policy_document.lambda[each.key].json
}

resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = local.lambdas
  name              = "/aws/lambda/${var.proyecto}-${each.key}"
  retention_in_days = var.retencion_logs_dias
}

resource "aws_lambda_function" "fn" {
  for_each         = local.lambdas
  function_name    = "${var.proyecto}-${each.key}"
  description      = each.value.descripcion
  role             = aws_iam_role.lambda[each.key].arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  architectures    = ["arm64"]
  memory_size      = 128
  timeout          = each.value.timeout
  filename         = data.archive_file.lambda[each.key].output_path
  source_code_hash = data.archive_file.lambda[each.key].output_base64sha256

  environment {
    variables = merge(each.value.env, { TZ_OFFSET_HORAS = local.tz_offset })
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.lambda[each.key].name
  }

  depends_on = [aws_iam_role_policy.lambda]
}
