variable "create_app" {
  description = "Create the Container App. Leave false until the first image has been pushed to ACR, then set true."
  type        = bool
  default     = false
}
