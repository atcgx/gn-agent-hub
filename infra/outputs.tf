output "api_hostname" {
  description = "The default hostname of the deployed Mock Ticket API."
  value       = azurerm_linux_web_app.app.default_hostname
}

output "api_url" {
  description = "The full HTTPS endpoint URL for the deployed API."
  value       = "https://${azurerm_linux_web_app.app.default_hostname}"
}