# Alarma de errores por Lambda -> mismo tópico SNS de alertas.

resource "aws_cloudwatch_metric_alarm" "errores" {
  for_each            = local.lambdas
  alarm_name          = "${var.proyecto}-${each.key}-errores"
  alarm_description   = "La λ ${each.key} tuvo errores en los últimos 5 minutos"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.fn[each.key].function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alertas.arn]
}
