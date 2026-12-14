export function sessionForDocument<T extends { documentId: string }>(
  session: T | null,
  documentId: string | null,
) {
  if (!session || !documentId || session.documentId !== documentId) return null;
  return session;
}

export function applyExplainResult<T extends { requestId: number }>(
  current: T | null,
  requestId: number,
  patch: Partial<T>,
): T | null {
  if (!current || current.requestId !== requestId) return current;
  return { ...current, ...patch };
}
