output "role_arn" {
  description = "Rol que asume cd.yml (aws-actions/configure-aws-credentials)."
  value       = aws_iam_role.github_actions.arn
}

output "bucket_state" {
  description = "Bucket del estado remoto de infra/terraform."
  value       = aws_s3_bucket.tfstate.id
}
