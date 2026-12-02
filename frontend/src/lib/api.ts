import type {
  APIResponse,
  ChatResult,
  ConversationState,
  ExperimentConfig,
  ExperimentResult,
  ParseResult,
} from "../types/contracts";

export class ApiError extends Error {
  constructor(
    message: string,
    public status = 0,
    public code = "NETWORK_ERROR",
    public requestId = "",
  ) {
    super(message);
  }
}

export async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 120_000);
  try {
    const response = await fetch(`/api/v1${path}`, {
      ...options,
      signal: controller.signal,
      headers: { "Content-Type": "application/json", ...options.headers },
    });
    let body: APIResponse<T>;
    try {
      body = await response.json();
    } catch {
      throw new ApiError(
        "服务返回了无法解析的响应，请检查后端和代理。",
        response.status,
        "INVALID_RESPONSE",
        response.headers.get("X-Request-ID") ?? "",
      );
    }
    if (!response.ok || body.error) {
      throw new ApiError(
        body.error?.message ?? "请求失败",
        response.status,
        body.error?.code ?? "HTTP_ERROR",
        body.request_id ?? "",
      );
    }
    if (body.data == null)
      throw new ApiError(
        "响应中缺少数据。",
        response.status,
        "INVALID_RESPONSE",
        body.request_id,
      );
    return body.data;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof Error && error.name === "AbortError")
      throw new ApiError("请求超时，请稍后重试。", 0, "CLIENT_TIMEOUT");
    throw new ApiError("无法连接后端，请检查服务和网络后重试。");
  } finally {
    clearTimeout(timer);
  }
}

const post = <T>(
  path: string,
  body: unknown,
  headers?: Record<string, string>,
) => request<T>(path, { method: "POST", body: JSON.stringify(body), headers });
export const api = {
  parse: (text: string, sessionId?: string) =>
    post<ParseResult>("/experiments/parse", {
      text,
      session_id: sessionId ?? null,
      preview_only: true,
    }),
  health: () => request<{ status: string }>("/health"),
  conversation: (sessionId: string) =>
    request<ConversationState>(
      `/conversations/${encodeURIComponent(sessionId)}`,
    ),
  start: (config: ExperimentConfig) =>
    post<ConversationState>("/conversations", { config }),
  revise: (sessionId: string, changes: Record<string, unknown>) =>
    post<ConversationState>(
      `/conversations/${encodeURIComponent(sessionId)}/revise`,
      { changes },
    ),
  run: (config: ExperimentConfig, sessionId: string) =>
    post<ExperimentResult>("/experiments/run", config, {
      "X-Session-ID": sessionId,
    }),
  load: (runId: string) =>
    request<ExperimentResult>(`/experiments/${encodeURIComponent(runId)}`),
  chat: (message: string, sessionId: string) =>
    post<ChatResult>("/chat", { message, session_id: sessionId }),
};

export function describeError(error: unknown): string {
  if (!(error instanceof ApiError))
    return error instanceof Error ? error.message : "发生未知错误";
  const advice: Record<string, string> = {
    SESSION_EXPIRED: "会话已过期，请重新确认配置。",
    CONTEXT_CONFLICT: "会话已失效，请重新确认配置。",
    CONFIG_CONFLICT: "配置与后端会话不一致，请重新确认。",
    VALIDATION_ERROR: "参数未通过后端校验，请检查输入。",
    MODEL_UNAVAILABLE: "模型服务暂不可用，请检查后端 Qwen 配置或稍后重试。",
    MODEL_TIMEOUT: "模型响应超时，可以保留需求后重试。",
  };
  return [
    advice[error.code],
    error.message,
    error.status ? `HTTP ${error.status}` : "",
    error.code,
    error.requestId ? `请求 ID：${error.requestId}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}
