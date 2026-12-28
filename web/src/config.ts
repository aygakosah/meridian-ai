// Addresses and ids of the services. Not secrets: every visitor's browser can read them.
// The deployed page gets them from Terraform (`terraform output -raw web_config`).

export const SERVICES = ["knowledge", "ops", "invoices", "late"] as const;
export type Service = (typeof SERVICES)[number];

export interface WebConfig {
  tenantId: string;
  clientId: string;
  apis: Record<Service, { url: string; scope: string }>;
}

/** Null in local development: the dev server adds the sign-in itself (vite.config.ts). */
export const config: WebConfig | null = import.meta.env.VITE_WEB_CONFIG
  ? (JSON.parse(import.meta.env.VITE_WEB_CONFIG as string) as WebConfig)
  : null;
