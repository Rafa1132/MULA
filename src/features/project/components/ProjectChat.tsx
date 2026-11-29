"use client";

// A project's chat with its Operator, in the shared chat screen (features/chat), so it looks and
// behaves like the workspace assistant. What only a project has stays here: replies streamed as
// they are written, a CSV attachment, and requests to other agents (with the relayed answer).
import { useEffect, useRef, useState } from "react";
import { AccountForm } from "@/features/auth";
import { Icon, Sidebar, ProjectSwitcher } from "@/common/components";
import { CsvAttachment, readChatStream } from "@/features/operator";
import type { AgentRequest, CsvFile } from "@/features/operator";
import { ChatComposer, ChatMessages, ChatStage, ChatSuggestions, MAX_MESSAGE, useChatComposer } from "@/features/chat";
import type { ChatLine, SlashCommand } from "@/features/chat";
import { ClaudeBlocks, ClaudeStatus, answerPermission, applyEvent, blocksText, browserStorage, canChange, interruptChat, isBlockEvent, loadCommands, modelFromCommandResult, modelLabel, normalizeSaved, readMode, writeMode } from "@/features/claude";
import type { ChatBlock, ModelOption, PermissionMode } from "@/features/claude";
import type { ChatEvent } from "@/features/operator";
import AgentRequestCard from "./AgentRequestCard";
import { attachRequests, placeRequest } from "../services/requests";
import { projectFetch } from "@/common/services/project";
import { getChat, NEW_CHAT, watchChat } from "@/features/chats/services/chats";
import type { ChatMessageRecord, WatchEvent } from "@/features/chats/types";
import { useProjectId } from "@/common/hooks/useProjectId";
import { AgentPicker, ConnectThisComputer, agentLabel, needsAgent, needsConnect, readProjectConnect, useAutoConnect } from "@/features/connect";
import type { CodingAgent } from "@/features/connect";
import { projectPath } from "@/common/services/project";
import { displayName, workspaceChatHref, workspaceHref } from "@/features/workspaces/services/workspaces";

type Message = {
  // A Claude Code reply: its text, tool activity and permission cards in order (the Chats page).
  blocks?: ChatBlock[];
  id: string;
  role: "user" | "assistant";
  text: string;
  note?: string;
  requests?: AgentRequest[];
  // Who sent a user message in a shared project chat (features/workspaces/members).
  author?: string;
};

/** A saved chat message as the page holds it. */
function fromSaved(message: ChatMessageRecord): Message {
  let author: string | undefined;
  if (message.author) author = message.author;
  return {
    id: String(message.id), role: message.role, text: message.text, note: message.note ?? undefined, blocks: normalizeSaved(message.blocks), author,
  };
}

// How long to wait before following a chat again after its live stream ends, growing up to the cap.
const WATCH_RETRY_MS = 1000;
const WATCH_RETRY_MAX_MS = 15000;

// The project's orchestrating agent, as it is named in server/agents/operator.md.
const AGENT_NAME = "Operator";

const suggestions = [
  { title: "Find my next step", text: "Help me choose the next practical step for my business. Ask me what you need to know." },
  { title: "Plan my day", text: "Help me create a daily operations checklist for my business." },
  { title: "Think through an idea", text: "I have a business idea. Help me think it through and decide where to begin." },
];

type Props = {
  // Which chat this is, on the Chats page: a chat's id, or "new" for a draft that its first message
  // creates. Left out, this is the project's single conversation (the hermes chat mode).
  chatId?: string;
  // A workspace's chat (features/workspaces): the workspace's name, and whether the chat runs it or
  // builds/edits it. Its first message creates that chat; links and the address point at the
  // workspace's pages.
  workspace?: string;
  kind?: "run" | "build";
  // The starters an empty chat offers, instead of the Operator's.
  starters?: { title: string; text: string }[];
  // Shown above the composer (the workspace's stage strip).
  banner?: React.ReactNode;
  // After every reply, finished or not (the stage strip refreshes).
  onReplyEnd?: () => void;
  // When a draft becomes a real chat, with its id.
  onChatCreated?: (chatId: string) => void;
};

export default function ProjectChat({ chatId, workspace, kind = "run", starters, banner, onReplyEnd, onChatCreated }: Props) {
  const projectId = useProjectId();
  const [account, setAccount] = useState<{ username: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [accountError, setAccountError] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [attachment, setAttachment] = useState<CsvFile | null>(null);
  const [readingCsv, setReadingCsv] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("Ready when you are");
  // Claude Code chat (the Chats page): the `/` menu, who may approve, where it works, how it treats edits.
  const claudeMode = chatId !== undefined;
  // In a project that runs Claude on each person's computer, a local Mula starts Mula Connect itself.
  useAutoConnect(projectId, claudeMode && account !== null);
  // Mula Connect projects: each person's chosen coding agent answers (features/connect AgentPicker).
  const [connectOn, setConnectOn] = useState(false);
  const [codingAgent, setCodingAgent] = useState<CodingAgent | null>(null);
  const [commands, setCommands] = useState<SlashCommand[] | undefined>(undefined);
  const [role, setRole] = useState("");
  const [folder, setFolderInfo] = useState<{ path: string; private: boolean } | null>(null);
  const [model, setModel] = useState("");
  const [models, setModels] = useState<ModelOption[]>([]);
  const [mode, setMode] = useState<PermissionMode>("manual");
  // Shared chats: the chat being followed live, and the teammate talking to Claude in it ("" when nobody
  // else is). `remoteReply` is the id of the bubble their reply streams into.
  const [watchId, setWatchId] = useState("");
  const [remoteAuthor, setRemoteAuthor] = useState("");
  const remoteReply = useRef<string | null>(null);
  const watchHandler = useRef<(event: WatchEvent) => void>(() => undefined);
  const controller = useRef<AbortController | null>(null);
  const sessionId = useRef<string | null>(null);
  // The chat messages are saved in: known up front for an existing chat, learned from the server
  // for a draft once its first message has been sent.
  const activeChat = useRef<string | null>(null);
  const redirecting = useRef(false);
  const composer = useChatComposer();
  const busy = composer.busy;

  // The composer's mic, live conversation and Stop act on this chat. Registered after every render
  // so they always see the latest state.
  useEffect(() => {
    composer.connect({ send: sendTurn, abort: stopReply });
  });
  useEffect(() => () => {
    controller.current?.abort();
    composer.connect(null);
  }, []);

  useEffect(() => {
    if (!claudeMode || !projectId || account === null) return;
    readProjectConnect(projectId).then((info) => setConnectOn(info.enabled)).catch(() => {
      // Without it the page simply offers no picker; a send still reports what is wrong.
    });
  }, [claudeMode, projectId, account]);

  // The live stream calls the latest handler, so it always sees the current state.
  useEffect(() => {
    watchHandler.current = onWatch;
  });

  // Follow the open chat live: a teammate's message and Claude's reply appear as they happen. When the
  // stream ends (a restart, a dropped connection) the saved chat is reloaded and it reconnects.
  useEffect(() => {
    if (!claudeMode || !watchId) return;
    const abort = new AbortController();
    let stopped = false;
    async function follow() {
      let delay = WATCH_RETRY_MS;
      while (!stopped) {
        try {
          await watchChat(watchId, (event) => watchHandler.current(event), abort.signal);
          delay = WATCH_RETRY_MS;
        } catch {
          // Offline, signed out or removed from the project: retry after a pause; the reload below says why if it fails.
        }
        if (stopped) return;
        await reloadChat(watchId);
        await new Promise((resolve) => window.setTimeout(resolve, delay));
        delay = Math.min(delay * 2, WATCH_RETRY_MAX_MS);
      }
    }
    void follow();
    return () => {
      stopped = true;
      abort.abort();
    };
  }, [watchId]);

  // Stop. In a Claude Code chat this is Esc: the reply ends but the chat and its session stay. If it
  // doesn't end on its own the connection is cut, which also stops Claude Code.
  function stopReply() {
    const abort = controller.current;
    if (!abort) return;
    const chat = activeChat.current;
    if (claudeMode && chat) {
      interruptChat(chat).catch(() => abort.abort());
      window.setTimeout(() => { if (controller.current === abort) abort.abort(); }, 5000);
      return;
    }
    abort.abort();
  }

  function chooseMode(next: PermissionMode) {
    setMode(next);
    writeMode(browserStorage(), next);
  }

  /** The saved chat, as stored, unless this page is sending a turn of its own right now. */
  async function reloadChat(id: string) {
    if (controller.current) return;
    try {
      const saved = await getChat(id);
      if (controller.current) return;
      setMessages(saved.messages.map(fromSaved));
      let author = "";
      if (saved.answering) author = saved.answering;
      setRemoteAuthor(author);
      if (!author) remoteReply.current = null;
    } catch {
      // Kept as it is; the next reconnect tries again.
    }
  }

  /** A teammate's turn in this chat. This page's own turns come through its own reply stream instead. */
  function onWatch(event: WatchEvent) {
    if (controller.current) return;
    if (event.type === "answering" && typeof event.author === "string") {
      setRemoteAuthor(event.author);
      setStatus(`${event.author} is talking to Claude…`);
      return;
    }
    if (event.type === "turn_started" && typeof event.author === "string") {
      const replyId = crypto.randomUUID();
      remoteReply.current = replyId;
      let text = "";
      if (typeof event.text === "string") text = event.text;
      setMessages((previous) => [
        ...previous,
        { id: crypto.randomUUID(), role: "user", text, author: event.author },
        { id: replyId, role: "assistant", text: "" },
      ]);
      setRemoteAuthor(event.author);
      setStatus(`${event.author} is talking to Claude…`);
      return;
    }
    if (event.type === "turn_ended") {
      if (!remoteAuthor && remoteReply.current === null) return;
      remoteReply.current = null;
      setRemoteAuthor("");
      setStatus("Ready when you are");
      // What was stored is the truth (ids, notes, the final blocks).
      void reloadChat(watchId);
      return;
    }
    const replyId = remoteReply.current;
    if (replyId !== null && isBlockEvent(event.type)) applyClaude(replyId, event as unknown as ChatEvent);
  }

  function applyClaude(id: string, chunk: ChatEvent) {
    setMessages((previous) => previous.map((message) => {
      if (message.id !== id) return message;
      const blocks = applyEvent(message.blocks ?? [], chunk);
      return { ...message, blocks, text: blocksText(blocks) };
    }));
  }

  async function answer(requestId: string, allow: boolean) {
    const chat = activeChat.current;
    if (!chat) return;
    setError("");
    try {
      await answerPermission(chat, requestId, allow);
    } catch (failure) {
      setError((failure as Error).message);
    }
  }

  function focusInput() {
    document.getElementById("message")?.focus();
  }

  function updateReply(id: string, text: string, note?: string) {
    setMessages((previous) =>
      previous.map((message) => {
        if (message.id === id) return { ...message, text, note };
        return message;
      }),
    );
  }

  function showRequest(messageId: string, request: AgentRequest) {
    setMessages((previous) => placeRequest(previous, messageId, request));
  }

  async function responseError(response: Response, fallback: string) {
    const failure = await response.json().catch(() => ({}));
    if (typeof failure.detail === "string") return new Error(failure.detail);
    return new Error(fallback);
  }

  // Requests change on the server too (another tab, expiry), so re-read them after a refusal.
  async function refreshRequests() {
    const response = await projectFetch("/api/conversation", { cache: "no-store" });
    if (!response.ok) return;
    const saved = await response.json();
    setMessages((previous) => attachRequests(previous, saved.requests));
  }

  async function declineRequest(requestId: string) {
    setError("");
    try {
      const response = await projectFetch(`/api/agents/requests/${requestId}/decline`, { method: "POST" });
      if (!response.ok) {
        setError((await responseError(response, "Could not update this request. Please retry.")).message);
        await refreshRequests();
        return;
      }
      const saved = await response.json();
      setMessages((previous) => attachRequests(previous, [saved.request]));
    } catch {
      setError("Could not reach Mula to update this request. Check your connection and retry.");
    }
  }

  // Runs the other agent, then streams the Operator's relay of its answer as a new reply.
  async function approveRequest(requestId: string) {
    if (controller.current) return;
    const abort = new AbortController();
    controller.current = abort;
    const relayId = crypto.randomUUID();
    let relayShown = false;
    let relay = "";
    let relayNote = "Answer from another agent";
    let current: AgentRequest | undefined;
    setError("");
    composer.setBusy(true);
    setStatus("Asking another agent…");
    try {
      const response = await projectFetch(`/api/agents/requests/${requestId}/approve`, { method: "POST", signal: abort.signal });
      if (!response.ok) {
        await refreshRequests();
        throw await responseError(response, "Could not start this request. Please retry.");
      }
      if (!response.body) throw new Error("Streaming is unavailable in this browser.");
      await readChatStream(response.body, (chunk) => {
        if (chunk.type === "request" && chunk.request) {
          // Requests the Operator makes while relaying belong under the relay.
          if (chunk.request.id === requestId) current = chunk.request;
          showRequest(relayId, chunk.request);
          if (chunk.request.id === requestId && chunk.request.status === "answered" && !relayShown) {
            relayShown = true;
            relayNote = `Answer from ${chunk.request.to_name}`;
            setMessages((previous) => [...previous, { id: relayId, role: "assistant", text: "" }]);
          }
        }
        if (chunk.type === "token" && typeof chunk.content === "string") {
          relay += chunk.content;
          updateReply(relayId, relay);
        }
        if (chunk.type === "done") {
          let note = relayNote;
          if (chunk.truncated) note += " · Reply reached its length limit.";
          updateReply(relayId, relay, note);
        }
      });
      if (abort.signal.aborted) return;
      composer.playReply(relay);
      setStatus("Ready when you are");
    } catch (failure) {
      // The server marks an unfinished request as failed; mirror that without reloading.
      if (current?.status === "running") showRequest(relayId, { ...current, status: "failed" });
      if (abort.signal.aborted) {
        if (relayShown) updateReply(relayId, relay, "Stopped by you.");
        setStatus("Reply stopped");
      } else {
        let detail = "Could not complete the request. Check your connection and try again.";
        if (failure instanceof Error) detail = failure.message;
        setError(detail);
        if (relayShown) updateReply(relayId, relay, "Reply incomplete.");
        setStatus("Could not complete request");
      }
    } finally {
      if (controller.current === abort) {
        controller.current = null;
        composer.setBusy(false);
      }
    }
  }

  async function sendTurn(rawText: string, onToken?: (token: string) => void): Promise<boolean> {
    let text = rawText.trim();
    if (controller.current || readingCsv || remoteAuthor || composer.dictation.isActive() || (!text && !attachment)) return false;
    if (!text) text = "Summarize this CSV and highlight useful findings.";
    const attachedCsv = attachment;
    let attachmentNote: string | undefined;
    if (attachedCsv) attachmentNote = `CSV: ${attachedCsv.name}`;

    // Unlock audio during the user's gesture, before waiting for the LLM.
    composer.unlockAudio();
    const abort = new AbortController();
    controller.current = abort;
    const replyId = crypto.randomUUID();
    const userId = crypto.randomUUID();
    setMessages((previous) => [
      ...previous,
      { id: userId, role: "user", text, note: attachmentNote },
      { id: replyId, role: "assistant", text: "" },
    ]);
    composer.setDraft("");
    setAttachment(null);
    setError("");
    composer.setBusy(true);
    setStatus(`Connecting to ${AGENT_NAME}…`);
    let reply = "";
    let firstToken = true;
    let completed = false;
    // `/model <x>` changes the model from the next turn on, so the label is updated from its answer.
    const switchedModel = claudeMode && /^\/model(\s|$)/.test(text);
    // "Go ahead" requests run as soon as the Operator's reply ends.
    const approvedInAdvance: string[] = [];
    const start = performance.now();

    try {
      const response = await projectFetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          stream: true,
          session_id: sessionId.current,
          chat_id: activeChat.current ?? undefined,
          permission_mode: claudeMode ? mode : undefined,
          workspace,
          kind,
          csv_file: attachedCsv,
        }),
        signal: abort.signal,
      });
      if (!response.ok) throw await responseError(response, "Please send a message of 1–8,000 characters and try again.");
      if (!response.body) throw new Error("Streaming is unavailable in this browser.");

      await readChatStream(response.body, (chunk) => {
        if (chunk.type === "session" && chunk.chat_id && !activeChat.current) {
          // The draft became a real chat: later messages join it, and the address names it.
          activeChat.current = chunk.chat_id;
          let address = projectPath(projectId, `/chats/${chunk.chat_id}`);
          if (workspace) address = workspaceChatHref(projectId, workspace, chunk.chat_id);
          window.history.replaceState(null, "", address);
          setWatchId(chunk.chat_id);
          onChatCreated?.(chunk.chat_id);
        }
        if (chunk.type === "memory") {
          const notes: string[] = [];
          if (chunk.note) notes.push(chunk.note);
          if (chunk.paths?.length) notes.push("Memory used: " + chunk.paths.join(", "));
          updateReply(userId, text, [attachmentNote, ...notes].filter(Boolean).join(" · "));
        }
        if (chunk.type === "attachment" && typeof chunk.note === "string") {
          updateReply(userId, text, chunk.note);
        }
        if (chunk.type === "token" && typeof chunk.content === "string") {
          if (firstToken) {
            setStatus(`Reply started in ${((performance.now() - start) / 1000).toFixed(1)}s`);
            firstToken = false;
          }
          reply += chunk.content;
          if (claudeMode) applyClaude(replyId, chunk);
          else updateReply(replyId, reply);
          if (!abort.signal.aborted) onToken?.(chunk.content);
        }
        if (chunk.type === "request" && chunk.request) {
          showRequest(replyId, chunk.request);
          if (chunk.request.approved_in_advance && chunk.request.status === "pending") approvedInAdvance.push(chunk.request.id);
        }
        if (claudeMode && isBlockEvent(chunk.type) && chunk.type !== "token") applyClaude(replyId, chunk);
        if (chunk.type === "init" && chunk.model) setModel(chunk.model);
        if (chunk.type === "answered_by") {
          // A model other than Claude answers (the OpenRouter coding agent); the reply says which.
          updateReply(replyId, reply, chunk.note);
          setStatus(`${chunk.model ?? agentLabel(codingAgent)} is answering`);
        }
        if (chunk.type === "permission_request") setStatus("Waiting for your approval");
        if (chunk.type === "result" && chunk.subtype === "error_during_execution") updateReply(replyId, reply, "Stopped by you.");
        if (chunk.type === "result" && switchedModel && chunk.text) {
          const named = modelFromCommandResult(chunk.text);
          if (named) setModel(named);
        }
        if (chunk.type === "done" && chunk.truncated) {
          updateReply(replyId, reply, "Reply reached its length limit. Ask for a shorter answer or a specific section.");
        }
      });
      if (abort.signal.aborted) return false;
      if (!onToken) composer.playReply(reply);
      setStatus("Ready when you are");
      completed = true;
      return true;
    } catch (failure) {
      if (!onToken || !abort.signal.aborted) setAttachment(attachedCsv);
      if (abort.signal.aborted) {
        let note = "Stopped by you.";
        if (onToken) note = "Voice reply interrupted.";
        updateReply(replyId, reply, note);
        setStatus("Reply stopped");
      } else {
        let detail = "Could not complete the reply. Check your connection and try again.";
        if (failure instanceof Error) detail = failure.message;
        setError(detail);
        updateReply(replyId, reply, "Reply incomplete.");
        // Restore the question so a failed request can be edited and sent again.
        composer.setDraft(text);
        setStatus("Could not complete reply");
      }
      return false;
    } finally {
      if (controller.current === abort) {
        controller.current = null;
        composer.setBusy(false);
        onReplyEnd?.();
        if (!onToken) requestAnimationFrame(focusInput);
        const next = approvedInAdvance[0];
        if (completed && next) void approveRequest(next);
      }
    }
  }

  async function loadAccount() {
    setAccountError("");
    const response = await fetch("/api/auth/me", { cache: "no-store" });
    if (response.status === 401) {
      setAccount(null);
      return;
    }
    if (!response.ok) throw new Error("Could not load your account. Check the backend and retry.");
    const user = await response.json();
    if (chatId === undefined) {
      // The single-conversation page. A project that runs the Chats page has no use for it.
      const chats = await projectFetch("/api/chats", { cache: "no-store" });
      if (chats.ok && (await chats.json()).runtime === "claude-code") {
        redirecting.current = true;
        window.location.replace(projectPath(projectId, "/chats"));
        return;
      }
      const conversation = await projectFetch("/api/conversation", { cache: "no-store" });
      if (!conversation.ok) throw new Error("Could not load your conversation. Please retry.");
      const saved = await conversation.json();
      sessionId.current = saved.session_id;
      const loaded = saved.messages.map((message: Message) => ({ ...message, id: String(message.id) }));
      setMessages(attachRequests(loaded, saved.requests ?? []));
    } else if (chatId !== NEW_CHAT) {
      const saved = await getChat(chatId);
      activeChat.current = saved.id;
      setMessages(saved.messages.map(fromSaved));
      if (saved.answering) setRemoteAuthor(saved.answering);
      setWatchId(saved.id);
    }
    setAccount(user);
    if (claudeMode) {
      // Not awaited: starting Claude Code to list its commands takes a moment, and the chat works without the menu.
      loadCommands().then((info) => {
        setCommands(info.commands);
        setModels(info.models);
        setRole(info.role);
        // The mode picked last in this browser carries over, within what this role may pick.
        setMode(readMode(browserStorage(), info.role));
        setFolderInfo(info.folder);
      }).catch(() => undefined);
    }
  }

  useEffect(() => {
    loadAccount().catch((failure: Error) => setAccountError(failure.message)).finally(() => {
      // Keep the loading screen up while the browser moves on to the Chats page.
      if (!redirecting.current) setLoading(false);
    });
  }, []);

  async function signOut() {
    composer.stopAll();
    composer.dictation.cancel();
    const response = await fetch("/api/auth/logout", { method: "POST" });
    if (!response.ok) { setError("Could not sign out. Please retry."); return; }
    // Also stop work started while the sign-out request was in flight.
    controller.current?.abort();
    composer.stopAll();
    composer.dictation.cancel();
    sessionId.current = null;
    setMessages([]);
    composer.setDraft("");
    setAttachment(null);
    setError("");
    setAccount(null);
    composer.setVoiceError("");
    setStatus("Ready when you are");
  }

  if (loading) return <main className="account-screen"><p role="status"><span className="shimmer">Opening your chat…</span></p></main>;
  if (accountError) return <main className="account-screen"><div><p role="alert">{accountError}</p><button onClick={() => { setLoading(true); loadAccount().catch((failure: Error) => setAccountError(failure.message)).finally(() => setLoading(false)); }}>Retry</button></div></main>;
  if (!account) return <AccountForm onSignedIn={loadAccount} />;

  function suggest(text: string) {
    composer.setDraft(text);
    focusInput();
  }

  const lines: ChatLine[] = messages.map((message) => {
    let body: React.ReactNode;
    if (message.blocks) body = <ClaudeBlocks blocks={message.blocks} canAnswer={canChange(role)} onAnswer={(requestId, allow) => void answer(requestId, allow)} />;
    // Teammates' lines are named; your own are not.
    let author: string | undefined;
    if (message.author && message.author !== account.username) author = message.author;
    return { id: message.id, role: message.role, text: message.text, note: message.note, body, author };
  });
  const requestsById = new Map(messages.map((message) => [message.id, message.requests ?? []]));
  // A workspace's chat names the workspace and links back to it; other chats are the Operator's.
  let speaker = AGENT_NAME;
  let section: "workspace" | "workspaces" = "workspace";
  let backHref = projectPath(projectId, "/chats");
  let backLabel = "← All chats";
  let offered = suggestions;
  if (starters) offered = starters;
  if (workspace) {
    speaker = displayName(workspace);
    section = "workspaces";
    backHref = workspaceHref(projectId, workspace);
    backLabel = `← ${speaker}`;
  }

  return (
    <div className="app-shell">
      <Sidebar active={section} username={account.username} onSignOut={signOut} busy={busy} />

      <main className="main-panel">
        <ChatStage composer={composer} name={speaker} title={`Chat with ${speaker}`}
          start={<>
            {chatId !== undefined && <a className="text-button chat-all-link" href={backHref}>{backLabel}</a>}
            <div className="chat-phone-only"><ProjectSwitcher /></div>
          </>}
          end={<div className="chat-phone-only">
            <a className="mobile-team-link" href={projectPath(projectId, "/workspaces")}>Workspaces</a>
            <a className="mobile-team-link" href={projectPath(projectId, "/memory")}>Memory</a>
            <button className="mobile-signout icon-button" aria-label="Sign out" onClick={signOut} disabled={busy}><Icon name="exit" /></button>
          </div>}>
          <ChatMessages lines={lines} speaker={speaker} onPlay={composer.playReply} playable={composer.canPlay}
            empty={<ChatSuggestions intro="Every beginning starts with a conversation." items={offered} onPick={suggest} disabled={busy} />}
            extra={(line) => (requestsById.get(line.id) ?? []).map((request) => <AgentRequestCard key={request.id} request={request} disabled={busy}
              onApprove={(id) => void approveRequest(id)} onDecline={(id) => void declineRequest(id)} />)} />
          <ChatComposer composer={composer} inputId="message" label={`Message ${speaker}`} placeholder={`Message ${speaker}`} maxLength={MAX_MESSAGE}
            blocked={readingCsv || remoteAuthor !== ""} sendsEmpty={attachment !== null} onSend={() => { void sendTurn(composer.draftValue.current); }}
            commands={claudeMode ? commands : undefined}
            above={<>
              {banner}
              {claudeMode && connectOn && projectId && <AgentPicker projectId={projectId} forceOpen={needsAgent(error)} disabled={busy}
                onChange={(view) => { setCodingAgent(view); if (needsAgent(error) && view.agent !== null) setError(""); }} />}
              {claudeMode && folder && <ClaudeStatus mode={mode} onMode={chooseMode} role={role} disabled={busy} folder={folder.path} isPrivate={folder.private} model={modelLabel(model, models)} />}
              {remoteAuthor && <div className="chat-remote" role="status">{remoteAuthor} is talking to Claude. You can send once the reply ends.</div>}
              {error && !needsAgent(error) && <div className="error" role="alert">
                {error}
                {needsConnect(error) && <ConnectThisComputer onConnected={() => setError("")} />}
              </div>}
            </>}
            wrap={(form) => <CsvAttachment value={attachment} onChange={setAttachment} onError={setError} onReading={setReadingCsv} disabled={busy || composer.live.state !== "off"}>{form}</CsvAttachment>} />
          <span className="sr-only" role="status">{status}</span>
        </ChatStage>
      </main>
    </div>
  );
}
