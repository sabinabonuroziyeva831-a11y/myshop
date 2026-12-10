# 14-mashg'ulot: myshop infratuzilmasi kod sifatida (Terraform / OpenTofu + Docker provayderi)
#   terraform init && terraform plan && terraform apply
terraform {
  required_version = ">= 1.6"
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 3.0"
    }
  }
}

provider "docker" {} # mahalliy Docker; Windows: host = "npipe:////./pipe/docker_engine"

resource "docker_network" "myshop" {
  name = "${var.env}-myshop"
}

resource "docker_volume" "db_data" {
  name = "${var.env}-orders-data"
}

resource "docker_image" "postgres" {
  name         = "postgres:16-alpine"
  keep_locally = true
}

resource "docker_container" "db" {
  name  = "${var.env}-db"
  image = docker_image.postgres.image_id
  wait  = true # baza "healthy" bo'lguncha kutish
  env = [
    "POSTGRES_USER=app",
    "POSTGRES_DB=orders",
    "POSTGRES_PASSWORD=${var.db_password}",
  ]
  networks_advanced {
    name    = docker_network.myshop.id
    aliases = ["db"]
  }
  volumes {
    volume_name    = docker_volume.db_data.name
    container_path = "/var/lib/postgresql/data"
  }
  healthcheck {
    test     = ["CMD-SHELL", "pg_isready -U app -d orders"]
    interval = "5s"
    retries  = 10
  }
}

resource "docker_container" "inventory" {
  name  = "${var.env}-inventory"
  image = var.inventory_image
  networks_advanced {
    name    = docker_network.myshop.id
    aliases = ["inventory"]
  }
}

resource "docker_container" "orders" {
  count = var.orders_replicas
  name  = "${var.env}-orders-${count.index + 1}"
  image = var.orders_image
  env = [
    "DATABASE_URL=postgresql://app:${var.db_password}@db:5432/orders",
    "INVENTORY_URL=http://inventory:8080",
    "INVENTORY_TIMEOUT=1",
    "CB_ENABLED=1",
  ]
  networks_advanced {
    name    = docker_network.myshop.id
    aliases = ["orders"]
  }
  read_only = true
  tmpfs     = { "/tmp" = "rw" }
  capabilities {
    drop = ["ALL"]
  }
  depends_on = [docker_container.db, docker_container.inventory]
}

resource "docker_container" "lb" {
  name  = "${var.env}-lb"
  image = "nginx:1.27-alpine"
  ports {
    internal = 80
    external = var.http_port
  }
  networks_advanced {
    name = docker_network.myshop.id
  }
  upload { # NGINX sozlamasi shablondan — nusxalar soni o'zgarsa, avtomatik yangilanadi
    file = "/etc/nginx/nginx.conf"
    content = templatefile("${path.module}/nginx.conf.tftpl", {
      backends = [for c in docker_container.orders : c.name]
    })
  }
}
