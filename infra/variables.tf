variable "resource_group_name" {
  description = "The name of the Azure Resource Group to create."
  type        = string
  default     = "mock-ticket-api-rg"
}

variable "location" {
  description = "The Azure region where resources will be deployed (e.g., West Europe, East US)."
  type        = string
  default     = "West Europe"
}