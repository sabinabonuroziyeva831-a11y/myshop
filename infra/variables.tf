variable "env" {
  description = "Muhit nomi: barcha resurslar shu prefiks bilan nomlanadi (dev, staging, prod)"
  type        = string
  default     = "dev"
}

variable "orders_replicas" {
  description = "orders nusxalari soni"
  type        = number
  default     = 2
  validation {
    condition     = var.orders_replicas >= 1 && var.orders_replicas <= 5
    error_message = "orders_replicas 1 dan 5 gacha bo'lishi kerak."
  }
}

variable "orders_image" {
  description = "orders image'i (CI quvuri qurgan teg, masalan ghcr.io/<login>/myshop-orders:<git-sha>)"
  type        = string
  default     = "myshop/orders:1.4"
}

variable "inventory_image" {
  type    = string
  default = "myshop/inventory:1.3"
}

variable "http_port" {
  type    = number
  default = 8090
}

variable "db_password" {
  description = "Ma'lumotlar bazasi paroli — faylga yozilmaydi: export TF_VAR_db_password=..."
  type        = string
  sensitive   = true
}
