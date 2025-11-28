terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.0"
    }
  }
}

provider "azurerm" {
  features {}
}

# -----------------------------------------------------------------------------
# Utilities
# -----------------------------------------------------------------------------

# Generates a cryptographically strong random suffix for resource naming.
# This ensures idempotency and prevents naming conflicts (HTTP 409) in global 
# namespaces (e.g., *.azurewebsites.net) during multi-user deployments.
resource "random_id" "unique_suffix" {
  byte_length = 4
}

# -----------------------------------------------------------------------------
# Infrastructure Resources
# -----------------------------------------------------------------------------

# Logical container for lifecycle management of the project's resources.
resource "azurerm_resource_group" "rg" {
  name     = var.resource_group_name
  location = var.location
}

# Compute infrastructure definition.
# Configured for Linux (required for Python/FastAPI) and the F1 Free Tier
# to minimize cost during non-production assessment testing.
resource "azurerm_service_plan" "plan" {
  name                = "${var.resource_group_name}-plan"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  os_type             = "Linux"
  sku_name            = "F1"
}

# PaaS runtime for the Ticketing API.
resource "azurerm_linux_web_app" "app" {
  name                = "${var.resource_group_name}-app-${random_id.unique_suffix.hex}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  service_plan_id     = azurerm_service_plan.plan.id

  site_config {
    application_stack {
      python_version = "3.11"
    }
    # Override default startup behavior to support the custom entry point (server.py).
    # Uses Gunicorn with Uvicorn workers for production-grade concurrency handling.
    app_command_line = "gunicorn -w 4 -k uvicorn.workers.UvicornWorker server:app"
  }

  app_settings = {
    # Maps the container's internal port (8000) to the App Service's HTTP ingress.
    "WEBSITES_PORT" = "8000"
    
    # Enables built-in build automation (e.g., pip install -r requirements.txt)
    # when using Zip Deploy or Local Git deployment methods.
    "SCM_DO_BUILD_DURING_DEPLOYMENT" = "true"
  }
}
