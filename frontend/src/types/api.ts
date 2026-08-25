export interface LoginResponse {
  access: string
  refresh: string
  user: { id: number; username: string }
}

export interface RefreshResponse {
  access: string
}

export interface Document {
  id: string
  title: string
  file_type: string
  status: "pending" | "processing" | "ready" | "error"
  chunk_count: number
  error_message: string
  /** Whether a card-preview PNG exists; fetch via /documents/:id/thumbnail/ */
  has_thumbnail: boolean
  preview_text: string | null
  created_at: string
  updated_at: string
}

export interface DocumentListItem {
  id: string
  title: string
  file_type: string
  status: "pending" | "processing" | "ready" | "error"
  chunk_count: number
  has_thumbnail: boolean
  preview_text: string | null
  created_at: string
}

export interface Conversation {
  id: string
  title: string
  is_archived: boolean
  created_at: string
  message_count: number
}

export interface Source {
  document: string
  /** Exact citation lookup keys — absent on messages stored before they existed. */
  document_id?: string
  chunk_id?: string
  position?: number
  excerpt: string
  /**
   * Relevance score from the retrieval pipeline. The scale depends on the
   * stage that produced the final ranking:
   *   - cosine similarity (~0-1, pure vector mode)
   *   - RRF fused rank score (~0.01-0.05, hybrid without reranking)
   *   - raw cross-encoder logit (any real number, reranked — the default)
   * Do NOT assume 0-1; see formatSourceScore() in sources-block.tsx.
   */
  score: number
}

export interface Chunk {
  id: string
  text: string
  position: number
  token_count: number
}

export interface Message {
  id: string
  role: "user" | "assistant"
  content: string
  sources: Source[]
  created_at: string
}

export interface PaginatedResponse<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}
