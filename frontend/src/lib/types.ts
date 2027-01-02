export interface Source {
  text?: string;
  source_file: string;
  chunk_index?: number;
  chunk_id?: string;
  heading_path?: string;
  similarity_score?: number | null;
  domain: string;
  reviewed?: boolean;
}

export interface RetrievalInfo {
  layer: string;
  refused?: boolean;
  cache_hit?: boolean;
  hyde_triggered?: boolean;
  anchor_best_similarity?: number | null;
  matched_pattern?: string | null;
  matched_question?: string | null;
  similarity?: number | null;
  topic?: string | null;
  rerank_top_score?: number | null;
  detected_domains?: Record<string, number> | null;
  retrieval_time_ms?: number | null;
  chunks_used?: number;
  candidates?: number;
}

export interface GatewayAttempt {
  model: string | null;
  provider: string | null;
  outcome: string | null;
}

export interface GatewaySkip {
  model: string | null;
  reason: string | null;
}

export interface GatewayInfo {
  query_type: string;
  final_model: string | null;
  provider?: string | null;
  was_fallback?: boolean;
  attempted?: GatewayAttempt[];
  skipped?: GatewaySkip[];
  ttft_ms?: number | null;
  latency_ms?: number | null;
  total_ms?: number | null;
  tokens?: { input: number; output: number; reasoning: number; estimated: boolean };
  cached?: boolean;
}

export interface TokenEvent {
  token: string;
  done: false;
}

export interface FinalEvent {
  token: string;
  done: true;
  query_id?: string;
  sources?: Source[];
  retrieval?: RetrievalInfo;
  gateway?: GatewayInfo;
  cached?: boolean;
  partial?: boolean;
  error?: string;
}

export interface MetaEvent {
  type: "meta";
  conversation_id: string | null;
  query_id: string;
  rewritten_query: string | null;
}

export type StreamEvent = TokenEvent | FinalEvent | MetaEvent;

export const FEEDBACK_REASONS = [
  { value: "wrong", label: "Wrong answer" },
  { value: "incomplete", label: "Incomplete" },
  { value: "wrong_sources", label: "Wrong sources" },
  { value: "should_refuse", label: "Should have refused" },
  { value: "other", label: "Other" },
] as const;

export type FeedbackReason = (typeof FEEDBACK_REASONS)[number]["value"];

export interface Feedback {
  rating: "up" | "down";
  reason: FeedbackReason | null;
  note: string;
}

export interface LogRow {
  query_id: string;
  query: string;
  domains?: string[] | null;
  layer?: string | null;
  refused?: boolean;
  partial?: boolean;
  cached?: boolean;
  top_rerank_score?: number | null;
  gateway?: { final_model?: string | null; query_type?: string };
  answer_preview?: string;
  feedback?: Feedback | null;
  created_at?: string;
}

export interface LogChunk {
  chunk_id: string;
  source_file: string;
  domain: string;
  heading_path: string;
  rerank_score: number | null;
}

export interface LogDetail extends LogRow {
  answer: string;
  route?: {
    layer?: string | null;
    matched_intent?: { pattern: string; topic?: string; confidence?: number } | null;
    matched_anchor?: { question: string; similarity?: number; topic?: string } | null;
    anchor_best_similarity?: number | null;
    hyde_triggered?: boolean;
    refused?: boolean;
    cache_hit?: boolean;
  };
  retrieval?: {
    chunks?: LogChunk[];
    top_rerank_score?: number | null;
    detected_domains?: Record<string, number> | null;
    retrieval_time_ms?: number | null;
  };
  gateway: GatewayInfo;
}

export interface ResultData {
  answer: string;
  sources: Source[];
  retrieval: RetrievalInfo | null;
  gateway: GatewayInfo | null;
  partial: boolean;
  refused: boolean;
}

export interface User {
  id: string;
  email: string;
  display_name: string;
  avatar_url: string | null;
  role: "user" | "admin";
  plan: "free" | "admin";
  email_verified: boolean;
  has_password: boolean;
  identities: { provider: string; login: string | null }[];
}

export interface Usage {
  kind: "user" | "guest";
  plan: string;
  unlimited: boolean;
  bucket?: { tokens: number; capacity: number; refill_per_minute: number };
  daily?: { used: number; limit: number };
  active_streams?: number;
  max_concurrent_streams?: number;
  history?: { date: string; used: number }[];
}

export interface DeviceSession {
  id: string;
  created_at: string;
  last_used_at: string;
  device: string;
  ip: string | null;
  current: boolean;
}

export interface ConversationSummary {
  id: string;
  title: string;
  domains: string[] | null;
  created_at: string;
  updated_at: string;
  archived: boolean;
  message_count: number;
}

export interface StoredMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  rewritten_query: string | null;
  query_id: string | null;
  sources: Source[];
  route: { retrieval?: RetrievalInfo; gateway?: GatewayInfo } | null;
  partial: boolean;
  created_at: string;
}

export interface ChatError {
  kind: "rate_limited" | "network" | "http" | "interrupted";
  message: string;
  retryAfterS?: number;
  scope?: string;
}

/** Latency of a spoken answer, in milliseconds (docs/voice-protocol.md, "Latency metrics"). */
export interface VoiceMetrics {
  ttfa_ms: number | null;
  endpoint_ms: number | null;
  stt_ms: number | null;
  stt_model: string | null;
  rewrite_ms: number | null;
  retrieval_ms: number | null;
  llm_first_token_ms: number | null;
  first_sentence_ready_ms: number | null;
  tts_first_chunk_ms: number | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  rewrittenQuery: string | null;
  queryId: string | null;
  sources: Source[];
  retrieval: RetrievalInfo | null;
  gateway: GatewayInfo | null;
  partial: boolean;
  refused: boolean;
  status: "streaming" | "done" | "error";
  error?: ChatError;
  /** The question that produced this answer, kept so Retry can resend it. */
  question?: string;
  /** Only for an answer spoken to the end in this session. */
  voice?: VoiceMetrics;
}

export interface DomainInfo {
  id: string;
  display_name: string;
  description: string;
}

export interface KbDomain extends DomainInfo {
  doc_count: number;
  reviewed_count: number;
  reviewed_pct: number;
}

export interface KbDocSummary {
  filename: string;
  domain: string;
  topic: string;
  title: string;
  level: string | null;
  tags: string[];
  reviewed: boolean;
  last_reviewed: string | null;
  word_count: number;
}

export interface KbHeading {
  level: number;
  text: string;
  slug: string;
}

export interface KbDocDetail extends KbDocSummary {
  markdown: string;
  headings: KbHeading[];
  related: { domain: string; topic: string; title: string }[];
  references: string[];
}
