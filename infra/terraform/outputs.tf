output "api_url" {
  description = "URL base para el .env del nodo Fog (CLOUD_URL / API_URL)."
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "api_key" {
  description = "Valor del header x-api-key. Ver con: terraform output -raw api_key"
  value       = local.api_key
  sensitive   = true
}

output "tabla_eventos" {
  value = aws_dynamodb_table.eventos.name
}

output "tabla_nodos" {
  value = aws_dynamodb_table.nodos.name
}

output "bucket_reportes" {
  value = aws_s3_bucket.reportes.id
}

output "sns_topic_arn" {
  value = aws_sns_topic.alertas.arn
}

output "lambdas" {
  value = { for k, f in aws_lambda_function.fn : k => f.function_name }
}
