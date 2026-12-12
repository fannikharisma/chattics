import type { components } from "./api-types";

export type User = components["schemas"]["UserResponse"];
export type Me = components["schemas"]["MeResponse"];
export type PublicTenant = components["schemas"]["TenantPublicResponse"];
export type Tenant = components["schemas"]["TenantResponse"];
export type TenantUser = components["schemas"]["TenantUserResponse"];
export type TenantUserCreated = components["schemas"]["TenantUserCreateResponse"];
export type Context = components["schemas"]["ContextResponse"];
export type ContextIdentity = components["schemas"]["ContextIdentity"];
export type ContextTenant = components["schemas"]["ContextTenant"];

export type ConnectionFieldOption =
  components["schemas"]["ConnectionOptionResponse"];
export type ConnectionField = components["schemas"]["ConnectionFieldResponse"];
export type ConnectionFields = components["schemas"]["ConnectionFieldsResponse"];
export type ConnectionChecklistItem =
  components["schemas"]["ChecklistItemResponse"];
export type ConnectionTableSummary =
  components["schemas"]["TableSummaryResponse"];
export type ConnectionTest = components["schemas"]["ConnectionTestResponse"];
export type DataSource = components["schemas"]["DataSourceResponse"];

export type ModelSettings = components["schemas"]["ModelSettingsResponse"];
export type ModelTest = components["schemas"]["ModelTestResponse"];

export type ConversationSummary =
  components["schemas"]["ConversationSummaryResponse"];
export type ChatMessage = components["schemas"]["MessageResponse"];
export type AskAnswer = components["schemas"]["AnswerResponse"];

/** UI-only view model. The server never sends rows for stored answers. */
export type ThreadMessage = {
  key: string;
  messageId: string | null;
  role: "user" | "assistant";
  kind: ChatMessage["kind"];
  text: string | null;
  kpiName: string | null;
  verdict: ChatMessage["verdict"];
  columns: string[];
  rowCount: number | null;
};

export type LiveTable = {
  messageId: string;
  question: string;
  columns: string[];
  rows: unknown[][];
  rowCount: number;
};

export type SemanticJoin = components["schemas"]["SemanticJoinResponse"];
export type SemanticColumn = components["schemas"]["SemanticColumnResponse"];
export type SemanticTable = components["schemas"]["SemanticTableResponse"];
export type SemanticTableDetail =
  components["schemas"]["SemanticTableDetailResponse"];
export type SemanticTables = components["schemas"]["SemanticTablesResponse"];
export type SemanticTableUpdate = components["schemas"]["SemanticTableUpdate"];

export type KpiSummary = components["schemas"]["KpiSummaryResponse"];
export type KpiDetail = components["schemas"]["KpiDetailResponse"];
export type KpiWrite = components["schemas"]["KpiWriteRequest"];

export type WorkbookIssue = {
  sheet: string;
  row: number;
  message: string;
  suggestion: string | null;
};

export type WorkbookImportResult =
  components["schemas"]["WorkbookImportResponse"];

export type DatasetSummary =
  components["schemas"]["DatasetSummaryResponse"];
export type DatasetDetail = components["schemas"]["DatasetDetailResponse"];

export type ChartSummary = components["schemas"]["ChartSummaryResponse"];
export type ChartDetail = components["schemas"]["ChartResponse"];
export type ChartData = components["schemas"]["ChartDataResponse"];
export type ChartSuggestion =
  components["schemas"]["ChartSuggestionResponse"];

export type ShowData = components["schemas"]["ShowDataResponse"];

export type QueryLogRow = components["schemas"]["QueryLogRowResponse"];
export type QueryLogAsker = components["schemas"]["AskerResponse"];
export type QueryLogPage = components["schemas"]["QueryLogListResponse"];
export type QueryLogDetail = components["schemas"]["QueryLogDetailResponse"];

export type DashboardSummary =
  components["schemas"]["DashboardSummaryResponse"];
export type DashboardDetail = components["schemas"]["DashboardDetailResponse"];
export type DashboardItem = components["schemas"]["DashboardItemResponse"];
export type LayoutSuggestion =
  components["schemas"]["LayoutSuggestionResponse"];
