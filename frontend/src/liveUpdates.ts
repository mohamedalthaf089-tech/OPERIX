import { sessionRequest } from './api';

export interface LiveEvent {
  type: string;
  payload?: { title?: string; user_id?: number };
}

interface LiveUpdateHandlers {
  onEvent: (event: LiveEvent) => void;
  /** Connected again after a gap, so everything on screen may be out of date. */
  onMissedUpdates: () => void;
  onStatus: (connected: boolean) => void;
}

/** What tabs tell each other. The tab that reads the stream answers the question. */
type TabMessage = { event: LiveEvent } | { connected: boolean } | { question: 'connected?' };

const NAME = 'operix-live-updates';
const RETRY_MS = 3000;

const pause = (signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    window.setTimeout(resolve, RETRY_MS);
    signal.addEventListener('abort', () => resolve(), { once: true });
  });

/** Reads the stream until it ends or is cut off. The browser's own EventSource can't send the session along. */
async function readStream(signal: AbortSignal, onEvent: (event: LiveEvent) => void): Promise<void> {
  try {
    const response = await sessionRequest('/api/events/stream', { signal });
    const reader = response.body!.getReader();
    const decoder = new TextDecoder();
    let text = '';
    for (let part = await reader.read(); !part.done; part = await reader.read()) {
      text += decoder.decode(part.value, { stream: true });
      const messages = text.split('\n\n');
      text = messages.pop()!;
      for (const message of messages) {
        // Anything else is only a sign of life, sent when there is no news.
        if (message.startsWith('data: ')) onEvent(JSON.parse(message.slice('data: '.length)));
      }
    }
  } catch {
    // The caller tries again.
  }
}

/**
 * Listens for live updates while the tab is visible. Returns a function that stops it.
 *
 * Browsers allow only six connections to a server, so six tabs with a stream each would block everything else.
 * Therefore one tab reads the stream and passes on what it hears. When it is closed or hidden, the next one takes over.
 */
export function listenForUpdates({ onEvent, onMissedUpdates, onStatus }: LiveUpdateHandlers): () => void {
  let connected = false;
  let missedUpdates = document.hidden;
  let stop = () => {};

  const setConnected = (now: boolean) => {
    if (connected && !now) missedUpdates = true;
    connected = now;
    onStatus(now);
    if (now && missedUpdates) {
      missedUpdates = false;
      onMissedUpdates();
    }
  };

  const start = () => {
    const stopping = new AbortController();
    const { signal } = stopping;
    // Locks exist only on https and localhost. Elsewhere every tab reads the stream itself.
    const tabs = navigator.locks ? new BroadcastChannel(NAME) : null;
    let isReading = false;

    const receive = (message: TabMessage) => {
      if ('event' in message) onEvent(message.event);
      else if ('connected' in message) setConnected(message.connected);
      else if (isReading) tabs?.postMessage({ connected });
    };
    const tellAll = (message: TabMessage) => {
      tabs?.postMessage(message);
      receive(message);
    };

    const keepReading = async () => {
      isReading = true;
      tellAll({ connected: false }); // updates may have been lost since the previous tab stopped
      while (!signal.aborted) {
        await readStream(signal, (event) => tellAll(event.type === 'connected' ? { connected: true } : { event }));
        if (signal.aborted) return;
        tellAll({ connected: false });
        await pause(signal);
      }
    };

    if (tabs) {
      tabs.onmessage = ({ data }: MessageEvent<TabMessage>) => receive(data);
      tabs.postMessage({ question: 'connected?' });
      // Runs when it is this tab's turn. Fails if the tab stops listening before that, which is fine.
      navigator.locks.request(NAME, { signal }, keepReading).catch(() => {});
    } else {
      keepReading();
    }

    stop = () => {
      stopping.abort();
      tabs?.close();
      setConnected(false);
    };
  };

  const followVisibility = () => {
    stop();
    if (document.hidden) missedUpdates = true;
    else start();
  };

  document.addEventListener('visibilitychange', followVisibility);
  if (!document.hidden) start();
  return () => {
    document.removeEventListener('visibilitychange', followVisibility);
    stop();
  };
}
