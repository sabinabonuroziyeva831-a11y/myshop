output "url" {
  value = "http://localhost:${var.http_port}"
}

output "orders_containers" {
  value = [for c in docker_container.orders : c.name]
}
