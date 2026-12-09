export const ROLES = ["user", "tenant_admin"] as const;
export const STATUSES = ["active", "deactivated"] as const;

export const ROLE_DESCRIPTIONS = {
  user: "Asks Questions and builds Datasets, Charts and Dashboards.",
  tenant_admin:
    "Also manages the Data Source, AI, Semantic Layer and Users, and reads the Query Log.",
} as const;

export const STATUS_DESCRIPTIONS = {
  active: "Can sign in and use the product.",
  deactivated:
    "Can’t sign in. Their Conversations, Datasets, Charts and Dashboards are kept.",
} as const;