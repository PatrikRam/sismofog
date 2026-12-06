# API Gateway HTTP API (payload 2.0). La API key la valida la propia Lambda
# (header x-api-key), porque las HTTP API no tienen API keys nativas.

resource "aws_apigatewayv2_api" "http" {
  name          = "${var.proyecto}-api"
  protocol_type = "HTTP"
  description   = "Entrada HTTPS del nodo Fog a la capa serverless"
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/apigateway/${var.proyecto}-api"
  retention_in_days = var.retencion_logs_dias
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = var.throttle_rps
    throttling_burst_limit = var.throttle_burst
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api.arn
    format = jsonencode({
      requestId = "$context.requestId"
      ip        = "$context.identity.sourceIp"
      ruta      = "$context.routeKey"
      estado    = "$context.status"
      latencia  = "$context.integrationLatency"
    })
  }
}

locals {
  rutas = {
    "POST /eventos"   = "ingesta"
    "POST /heartbeat" = "ingesta"
    "GET /eventos"    = "consulta"
  }
  lambdas_api = toset(values(local.rutas))
}

resource "aws_apigatewayv2_integration" "lambda" {
  for_each               = local.lambdas_api
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.fn[each.key].invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "ruta" {
  for_each  = local.rutas
  api_id    = aws_apigatewayv2_api.http.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.lambda[each.value].id}"
}

resource "aws_lambda_permission" "api" {
  for_each      = local.lambdas_api
  statement_id  = "PermitirApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fn[each.key].function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}
