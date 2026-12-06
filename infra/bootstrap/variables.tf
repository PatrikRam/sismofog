variable "region" {
  description = "Región de AWS (la SCP de la organización solo permite us-east-2)."
  type        = string
  default     = "us-east-2"
}

variable "proyecto" {
  description = "Prefijo de todos los recursos."
  type        = string
  default     = "sismofog"
}

variable "github_repo" {
  description = "Repositorio owner/nombre autorizado a asumir el rol por OIDC."
  type        = string
  default     = "PatrikRam/sismofog"
}

variable "github_sub_prefixes" {
  description = <<-EOT
    Prefijos del claim "sub" del token OIDC que se aceptan. El repo usa el
    formato inmutable de GitHub (repo:OWNER@OWNER_ID/REPO@REPO_ID); se deja
    también el clásico por si se desactiva. Ver:
    gh api repos/PatrikRam/sismofog/actions/oidc/customization/sub
  EOT
  type        = list(string)
  default = [
    "repo:PatrikRam@104391546/sismofog@1483908695",
    "repo:PatrikRam/sismofog",
  ]
}

variable "github_branch" {
  description = "Rama que puede desplegar (cd.yml solo corre al fusionar aquí)."
  type        = string
  default     = "main"
}

variable "alert_email" {
  description = "Correo para las alertas de presupuesto y de SismoFog (SNS). No se sube al repo: va en terraform.tfvars."
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email)) && !strcontains(var.alert_email, "ejemplo")
    error_message = "Pon tu correo real en terraform.tfvars (no el de ejemplo)."
  }
}

variable "presupuesto_usd" {
  description = "Límite mensual del presupuesto en USD."
  type        = number
  default     = 5
}
