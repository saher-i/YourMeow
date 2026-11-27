export interface ModelSettings {
  provider: string;
  name: string;
  base_url: string | null;
  temperature: number | null;
  max_tokens: number | null;
  inference?: { thinking: "on" | "off" | null } | null;
}

export interface InferenceMetrics {
  schema_version: string;
  values: Record<string, { value: number; unit: string; source: string }>;
  thinking_observation: string;
}
export interface Agent {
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
export interface RuntimeEvent {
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
    | "conversation_created"
    | "runtime_event"
    | "run_cancelled"
    | "run_failed"
    | "error";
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
