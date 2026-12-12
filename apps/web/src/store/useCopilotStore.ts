"use client";

import { create } from "zustand";
import { copilotSocketUrl } from "@/lib/api";
import type { CopilotFrame } from "@/types/api";
import type { ChatMessage, ToolCall } from "@/types/graph";

type CopilotState = {
  messages: ChatMessage[];
  streaming: boolean;
  /** True between a `thinking` frame and the next `token`/`tool` frame. */
  thinking: boolean;
  runId: string | null;
  attach: (runId: string | null) => void;
  send: (text: string) => void;
  clear: () => void;
};

let socket: WebSocket | null = null;
let streamedMessageId: string | null = null;

function nextId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `msg-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function appendChunk(chunk: string): void {
  if (!streamedMessageId) return;
  const target = streamedMessageId;
  useCopilotStore.setState((state) => ({
    thinking: false,
    messages: state.messages.map((message) =>
      message.id === target ? { ...message, text: message.text + chunk } : message,
    ),
  }));
}

function attachTool(tool: ToolCall): void {
  if (!streamedMessageId) return;
  const target = streamedMessageId;
  useCopilotStore.setState((state) => ({
    thinking: false,
    messages: state.messages.map((message) =>
      message.id === target
        ? { ...message, tools: [...(message.tools ?? []), tool] }
        : message,
    ),
  }));
}

function handleFrame(frame: CopilotFrame): void {
  if (frame.type === "ready") {
    const id = nextId();
    streamedMessageId = id;
    useCopilotStore.setState((state) => ({
      streaming: true,
      thinking: true,
      messages: [...state.messages, { id, role: "assistant", text: "" }],
    }));
    return;
  }
  if (frame.type === "thinking") {
    useCopilotStore.setState({ thinking: true });
    return;
  }
  if (frame.type === "token") {
    appendChunk(frame.text ?? "");
    return;
  }
  if (frame.type === "tool") {
    attachTool({
      tool: frame.tool ?? "tool",
      args: frame.args ?? "",
      result: frame.result ?? "",
      status: frame.status ?? "done",
    });
    return;
  }
  if (frame.type === "done") {
    streamedMessageId = null;
    useCopilotStore.setState({ streaming: false, thinking: false });
  }
}

function closeSocket(): void {
  if (socket) {
    socket.onmessage = null;
    socket.onclose = null;
    socket.onerror = null;
    socket.close();
  }
  socket = null;
  streamedMessageId = null;
}

export const useCopilotStore = create<CopilotState>((set, get) => ({
  messages: [],
  streaming: false,
  thinking: false,
  runId: null,

  attach: (runId) => {
    if (runId !== null && runId === get().runId && socket !== null) return;
    closeSocket();

    if (!runId) {
      set({ runId: null, streaming: false, thinking: false });
      return;
    }

    set({ runId, messages: [], streaming: true, thinking: true });
    void (async () => {
      let url: string;
      try {
        url = await copilotSocketUrl(runId);
      } catch {
        set({ streaming: false, thinking: false });
        return;
      }
      // A newer attach() may have superseded this one while the ticket was in
      // flight; opening now would leak a socket nothing owns.
      if (get().runId !== runId) return;

      const ws = new WebSocket(url);
      socket = ws;

      ws.onmessage = (event: MessageEvent) => {
        try {
          handleFrame(JSON.parse(String(event.data)) as CopilotFrame);
        } catch {
          // Ignore malformed frames rather than tearing down the socket.
        }
      };
      ws.onerror = () => set({ streaming: false, thinking: false });
      ws.onclose = (event: CloseEvent) => {
        socket = null;
        const messages = get().messages;
        if (event.code === 4401) {
          set({
            streaming: false,
            thinking: false,
            messages: [
              ...messages,
              {
                id: nextId(),
                role: "assistant",
                text: "The copilot socket rejected its stream ticket. Run the analysis again to mint a fresh one.",
              },
            ],
          });
          return;
        }
        if (event.code === 4403) {
          set({
            streaming: false,
            thinking: false,
            messages: [
              ...messages,
              {
                id: nextId(),
                role: "assistant",
                text: "This run belongs to a different token, so the copilot cannot read it.",
              },
            ],
          });
          return;
        }
        set({ streaming: false, thinking: false });
      };
    })();
  },

  send: (text) => {
    const question = text.trim();
    if (!question) return;

    const userMessage: ChatMessage = { id: nextId(), role: "user", text: question };

    if (socket === null || socket.readyState !== WebSocket.OPEN) {
      set((state) => ({
        messages: [
          ...state.messages,
          userMessage,
          {
            id: nextId(),
            role: "assistant",
            text: "The copilot is not attached to a run yet. Analyse a query first.",
          },
        ],
      }));
      return;
    }

    const answerId = nextId();
    streamedMessageId = answerId;
    set((state) => ({
      streaming: true,
      thinking: true,
      messages: [
        ...state.messages,
        userMessage,
        { id: answerId, role: "assistant", text: "" },
      ],
    }));
    socket.send(JSON.stringify({ type: "question", text: question }));
  },

  clear: () => {
    streamedMessageId = null;
    set({ messages: [], thinking: false });
  },
}));
