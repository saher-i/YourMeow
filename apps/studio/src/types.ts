export interface InteractionView {
  mode: string;
  expanded?: boolean;
  private_label?: string;
  placeholder?: string;
  setup_action?: string;
  setup_submit_label?: string;
  summary_title?: string;
  title?: string;
  status?: string;
  can_send: boolean;
  user_label?: string;
  plain_text?: boolean;
  notice?: string;
  setup_schema?: Record<string, unknown> | null;
  setup_value?: Record<string, unknown>;
  setup_format?: "form" | "json";
  setup_example?: Record<string, unknown>;
  fields?: Record<string, unknown>;
  records?: Record<string, unknown>[];
  records_title?: string;
  summary?: Record<string, unknown> | null;
  public_messages?: { id: string; speaker: string; text: string }[];
  actions?: {
    id: string;
    label: string;
    confirm?: string;
    payload?: Record<string, unknown>;
  }[];
}
export interface ModelSettings {
  tool_calling?: "native" | "structured";
  provider: string;
  name: string;
  base_url: string | null;
  temperature: number | null;
  max_tokens: number | null;
  inference?: { thinking: "on" | "off" | null } | null;
}

export interface InferenceMetrics {
  schema_version: string;
  requested_thinking?: "off" | "on" | null;
  values: Record<string, { value: number; unit: string; source: string }>;
  thinking_observation: string;
}
export interface RouterSettings {
  fallback_models?: ModelSettings[];
  route_format?: "named_routes";
  thinking_on_description?: string;
  thinking_off_description?: string;
  enabled: boolean;
  model: ModelSettings;
  timeout_seconds: number;
}
export interface RoutingTrace {
  attempts?: {
    provider: string;
    model: string;
    status: string;
    fallback_reason?: string | null;
    duration_seconds?: number | null;
  }[];
  route_format?: "boolean" | "named_routes";
  selected_route?: string | null;
  // Read-only compatibility for older records, never a selectable backend.
  implementation?: "generative" | "classifier";
  predicted_label?: string | null;
  thinking_probability?: number | null;
  no_thinking_probability?: number | null;
  prediction_score?: number | null;
  threshold_applied?: boolean;
  confidence_threshold?: number | null;
  device?: string | null;
  initialization_seconds?: number | null;
  prediction_seconds?: number | null;
  forward_seconds?: number | null;
  model_reused?: boolean | null;
  context_mode?: string | null;
  context_truncated?: boolean | null;
  input_token_count?: number | null;
  status: string;
  model: string;
  provider: string;
  decision?: { requires_thinking: boolean } | null;
  skip_reason?: string | null;
  fallback_reason?: string | null;
  duration_seconds?: number | null;
  usage?: Usage | null;
}
export interface PlanningSettings {
  router?: RouterSettings | null;
  enabled: boolean;
  reasoning_mode: "adaptive" | "on" | "off" | "configured";
  model: ModelSettings;
  timeout_seconds: number;
}
export interface PlanningTrace {
  router?: RoutingTrace | null;
  planner_invoked?: boolean | null;
  output_text?: string | null;
  status: string;
  provider: string;
  model: string;
  actual_model?: string | null;
  reasoning_mode: string;
  applied_thinking?: string | null;
  decision?: {
    complexity: string;
    thinking: string;
    justification: string;
    checklist: string[];
    constraints: string[];
    missing_information: string[];
  } | null;
  fallback_reason?: string | null;
  duration_seconds?: number | null;
  usage?: Usage | null;
}
export interface Agent {
  modes?: { id: string; label: string }[];
  planner_models?: ModelSettings[];
  router_models?: ModelSettings[];
  planning?: PlanningSettings | null;
  allowed_models?: [string, string][] | null;
  id: string;
  name: string;
  description: string;
  examples: string[];
  model: ModelSettings;
}
export interface ToolCall {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
}
export interface ToolResult {
  retryable?: boolean | null;
  error_details?: unknown;
  tool_call_id: string;
  tool_name: string;
  success: boolean;
  output: unknown;
  error: string | null;
  duration_seconds: number;
}
export interface Usage {
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
}
export interface CacheTrace {
  status: "hit" | "miss" | "shadow" | "error" | "ineligible";
  source?: "exact" | "verified_alias" | null;
  entry_id?: string | null;
  reviewed_by?: string | null;
  similarity?: number | null;
  duration_seconds: number;
  embedding_seconds?: number | null;
  index_seconds?: number | null;
  error?: string | null;
}
export interface RuntimeEvent {
  cache?: CacheTrace | null;
  acknowledgement?: string | null;
  acknowledgement_details?: {
    source: string;
    category?: string | null;
    similarity?: number | null;
    margin?: number | null;
    selection_seconds?: number;
    fallback_reason?: string | null;
  } | null;
  planning?: PlanningTrace | null;
  type: string;
  run_id: string;
  agent: string;
  node: string | null;
  model_calls: number;
  tool_calls: number;
  tool_call_id?: string;
  tool_name?: string;
  tool_call?: ToolCall;
  tool_result?: ToolResult;
  duration_seconds?: number | null;
  error?: string;
  usage?: Usage;
  inference_metrics?: InferenceMetrics | null;
  model_event?: { type: string; delta?: string; tool_call?: ToolCall };
  result?: { status: string; error?: string; response?: { content: string } };
}
export interface WireEvent {
  type:
    | "interaction_state"
    | "conversation_created"
    | "runtime_event"
    | "run_cancelled"
    | "run_failed"
    | "error";
  interaction?: InteractionView | null;
  conversation_id?: string;
  agent_id?: string;
  request_id?: string;
  run_id?: string;
  error?: string;
  elapsed_seconds?: number;
  recording_mode?: RecordingMode;
  recording_status?: string;
  warning?: string;
  event?: RuntimeEvent;
}
export interface ToolCardState {
  retryable?: boolean | null;
  errorDetails?: unknown;
  id: string;
  name: string;
  status: "Requested" | "Running" | "Completed" | "Failed" | "Interrupted";
  arguments?: Record<string, unknown>;
  result?: unknown;
  duration?: number;
  error?: string;
}
export interface Turn {
  id: string;
  user: string;
  status:
    "queued" | "running" | "completed" | "failed" | "cancelled" | "interrupted";
  runId?: string;
  answer?: string;
  acknowledgement?: string;
  cache?: CacheTrace;
  draft?: string;
  error?: string;
  tools: Record<string, ToolCardState>;
  events: RuntimeEvent[];
  model: ModelSettings;
  modelCalls: number;
  toolCalls: number;
  elapsed?: number;
  usage?: Usage;
  usageModelCalls?: number;
  historical?: boolean;
  recordingStatus?: string;
}
export interface Conversation {
  interaction?: InteractionView | null;
  id: string;
  agentId: string;
  title: string;
  turns: Turn[];
  recordingMode?: RecordingMode;
  readonly?: boolean;
}
export interface State {
  conversations: Record<string, Conversation>;
  activeId: string | null;
  selectedAgent: string | null;
  error: string | null;
  connected: boolean;
}

export type RecordingMode = "off" | "metadata" | "full";
export interface SavedSession {
  id: string;
  agent_id: string;
  agent_name: string;
  title: string;
  updated_at: string;
  recording_mode: RecordingMode;
  restorable: boolean;
  status: string;
}
export interface SavedConversation {
  interaction?: InteractionView | null;
  session: SavedSession;
  active: boolean;
  runs: {
    run: {
      id: string;
      status: string;
      model_config_snapshot: ModelSettings;
      duration_seconds: number | null;
      error: string | null;
      recording_status: string;
      model_calls: number;
      tool_calls: number;
      usage: Usage | null;
    };
    turn: {
      id: string;
      user_message: string | null;
      status: string;
      final_response: { content: string } | null;
    };
    events: RuntimeEvent[];
  }[];
}
