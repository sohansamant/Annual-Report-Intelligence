export interface SSEFrame {
  event: string
  data: unknown
}

export interface StreamOptions {
  signal?: AbortSignal
  onFrame: (frame: SSEFrame) => void
}

export async function streamSSE(
  url: string,
  body: unknown,
  { signal, onFrame }: StreamOptions,
): Promise<void> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
  })

  if (!response.ok) {
    let detail = `Request failed with ${response.status}`
    try {
      const payload = await response.json()
      if (payload?.detail) detail = String(payload.detail)
    } catch {}
    throw new Error(detail)
  }

  if (!response.body) throw new Error('Response has no body to stream')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      // Frames are separated by a blank line. Anything after the last separator is an incomplete frame and stays in the buffer.
      let separator = buffer.indexOf('\n\n')
      while (separator !== -1) {
        const raw = buffer.slice(0, separator)
        buffer = buffer.slice(separator + 2)
        const frame = parseFrame(raw)
        if (frame) onFrame(frame)
        separator = buffer.indexOf('\n\n')
      }
    }

    // Flush a trailing frame that arrived without its terminator.
    const tail = parseFrame(buffer)
    if (tail) onFrame(tail)
  } finally {
    reader.releaseLock()
  }
}

function parseFrame(raw: string): SSEFrame | null {
  const trimmed = raw.trim()
  if (!trimmed) return null

  let event = 'message'
  const dataLines: string[] = []

  for (const line of trimmed.split('\n')) {
    if (line.startsWith(':')) {
      continue
    }
    if (line.startsWith('event:')) {
      event = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart())
    }
  }

  if (dataLines.length === 0) return null

  const payload = dataLines.join('\n')
  try {
    return { event, data: JSON.parse(payload) }
  } catch {
    return { event, data: payload }
  }
}
