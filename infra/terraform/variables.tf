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

variable "lambdas_dir" {
  description = "Carpeta con el código de las Lambdas (una subcarpeta por función con handler.py)."
  type        = string
  default     = "../../cloud/lambdas"
}

variable "alert_email" {
  description = "Correo suscrito al tópico SNS de alertas. Vacío = sin suscripción. El pipeline lo lee de s3://<bucket-state>/config/terraform.tfvars."
  type        = string
  default     = ""
}

variable "api_key" {
  description = "API key que el nodo Fog manda en el header x-api-key. Vacío = se genera una aleatoria (terraform output -raw api_key)."
  type        = string
  default     = ""
  sensitive   = true
}

variable "minutos_sin_heartbeat" {
  description = "Minutos sin heartbeat para que la λ vigía marque un nodo como caído."
  type        = number
  default     = 3
}

variable "retencion_logs_dias" {
  description = "Retención de los log groups de CloudWatch."
  type        = number
  default     = 7
}

variable "throttle_rps" {
  description = "Peticiones/s permitidas en la API (protege el presupuesto ante abuso)."
  type        = number
  default     = 20
}

variable "throttle_burst" {
  description = "Ráfaga máxima de peticiones en la API."
  type        = number
  default     = 40
}
