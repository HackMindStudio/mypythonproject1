import { MaterialCommunityIcons } from "@expo/vector-icons";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

const C = {
  bg: "#0E1116",
  card: "#161B22",
  card2: "#21262D",
  text: "#F0F2F5",
  muted: "#8B949E",
  orange: "#FF6B35",
  border: "#30363D",
  red: "#DA3633",
};

type Role = "user" | "assistant";
type Message = { message_id: string; role: Role; content: string; created_at: string };
type Conversation = {
  conversation_id: string;
  title: string;
  updated_at: string;
  message_count: number;
};
type Config = {
  subscription: { tier: string; label: string; daily_message_limit: number };
  actions: { name: string; label: string; description: string; requires_tier: string }[];
  coach_name: string;
  suggested_prompts: string[];
};

type Props = {
  token: string;
  apiBase: string;
  goBack: () => void;
};

const Icon = ({ name, size = 22, color = C.text }: { name: any; size?: number; color?: string }) => (
  <MaterialCommunityIcons name={name} size={size} color={color} />
);

const errMessage = (e: any): string =>
  (e && (e.message || e.toString())) || "Something went wrong";

export default function ForgeAICoach({ token, apiBase, goBack }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [config, setConfig] = useState<Config | null>(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastFailed, setLastFailed] = useState<string | null>(null);
  const listRef = useRef<FlatList<Message>>(null);

  const request = useCallback(
    async (path: string, options: RequestInit = {}) => {
      const r = await fetch(`${apiBase}${path}`, {
        ...options,
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || `Request failed (${r.status})`);
      return body;
    },
    [apiBase, token]
  );

  const refreshConversations = useCallback(async () => {
    try {
      const data = await request("/ai/conversations");
      setConversations(data.conversations || []);
    } catch {
      // non-fatal
    }
  }, [request]);

  useEffect(() => {
    (async () => {
      try {
        const cfg = await request("/ai/config");
        setConfig(cfg);
      } catch (e: any) {
        setError(errMessage(e));
      }
      refreshConversations();
    })();
  }, [refreshConversations, request]);

  const loadConversation = useCallback(
    async (id: string) => {
      setHistoryOpen(false);
      setError(null);
      try {
        const data = await request(`/ai/conversations/${id}`);
        setConversationId(data.conversation.conversation_id);
        setMessages(data.messages || []);
        setTimeout(() => listRef.current?.scrollToEnd({ animated: false }), 60);
      } catch (e: any) {
        setError(errMessage(e));
      }
    },
    [request]
  );

  const newConversation = useCallback(() => {
    setConversationId(null);
    setMessages([]);
    setError(null);
    setLastFailed(null);
    setHistoryOpen(false);
  }, []);

  const deleteConversation = useCallback(
    async (id: string) => {
      try {
        await request(`/ai/conversations/${id}`, { method: "DELETE" });
        setConversations((prev) => prev.filter((c) => c.conversation_id !== id));
        if (conversationId === id) newConversation();
      } catch (e: any) {
        setError(errMessage(e));
      }
    },
    [conversationId, newConversation, request]
  );

  const send = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || sending) return;
      setSending(true);
      setError(null);
      setLastFailed(null);
      setInput("");
      const optimisticId = `optimistic_${Date.now()}`;
      const optimistic: Message = {
        message_id: optimisticId,
        role: "user",
        content: trimmed,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimistic]);
      setTimeout(() => listRef.current?.scrollToEnd({ animated: true }), 30);
      try {
        const body: any = { message: trimmed };
        if (conversationId) body.conversation_id = conversationId;
        const data = await request("/ai/chat", { method: "POST", body: JSON.stringify(body) });
        setConversationId(data.conversation.conversation_id);
        setMessages((prev) => {
          const kept = prev.filter((m) => m.message_id !== optimisticId);
          return [...kept, data.user_message, data.assistant_message];
        });
        setTimeout(() => listRef.current?.scrollToEnd({ animated: true }), 60);
        refreshConversations();
      } catch (e: any) {
        setMessages((prev) => prev.filter((m) => m.message_id !== optimisticId));
        setError(errMessage(e));
        setLastFailed(trimmed);
      } finally {
        setSending(false);
      }
    },
    [conversationId, refreshConversations, request, sending]
  );

  const suggestions = useMemo(
    () => config?.suggested_prompts || [],
    [config?.suggested_prompts]
  );

  const showEmpty = messages.length === 0 && !sending;

  return (
    <View style={styles.container} testID="forge-ai-screen">
      <View style={styles.header}>
        <Pressable onPress={goBack} style={styles.iconButton} testID="forge-ai-back-button">
          <Icon name="chevron-left" size={26} />
        </Pressable>
        <View style={styles.headerTitleWrap}>
          <Text style={styles.kicker}>FORGE AI</Text>
          <Text style={styles.headerTitle}>Your personal coach</Text>
        </View>
        <Pressable
          onPress={() => {
            refreshConversations();
            setHistoryOpen(true);
          }}
          style={styles.iconButton}
          testID="forge-ai-history-button"
        >
          <Icon name="history" size={22} />
        </Pressable>
        <Pressable
          onPress={newConversation}
          style={[styles.iconButton, { marginLeft: 8 }]}
          testID="forge-ai-new-button"
        >
          <Icon name="plus" size={22} />
        </Pressable>
      </View>

      {config ? (
        <View style={styles.tierRow} testID="forge-ai-tier-row">
          <View style={styles.tierBadge}>
            <Icon name="shield-star-outline" size={14} color={C.orange} />
            <Text style={styles.tierText}>{config.subscription.label} tier</Text>
          </View>
          <Text style={styles.tierMeta}>{config.actions.length} coaching actions ready</Text>
        </View>
      ) : null}

      <FlatList
        ref={listRef}
        style={styles.list}
        data={messages}
        keyExtractor={(m) => m.message_id}
        contentContainerStyle={
          showEmpty ? styles.listEmpty : { paddingHorizontal: 16, paddingBottom: 20 }
        }
        keyboardShouldPersistTaps="handled"
        renderItem={({ item }) => (
          <View
            testID={`forge-ai-message-${item.role}`}
            style={[
              styles.bubble,
              item.role === "user" ? styles.bubbleUser : styles.bubbleAI,
            ]}
          >
            {item.role === "assistant" ? (
              <View style={styles.aiTag}>
                <Icon name="robot-outline" size={12} color={C.orange} />
                <Text style={styles.aiTagText}>Forge AI</Text>
              </View>
            ) : null}
            <Text style={styles.bubbleText}>{item.content}</Text>
          </View>
        )}
        ListEmptyComponent={
          <View style={styles.emptyWrap} testID="forge-ai-empty">
            <View style={styles.emptyIcon}>
              <Icon name="robot-happy-outline" size={38} color={C.orange} />
            </View>
            <Text style={styles.emptyTitle}>Meet Forge AI</Text>
            <Text style={styles.emptyBody}>
              Ask about training, nutrition, recovery, or your next session. Your goals and profile
              are already loaded in.
            </Text>
            <View style={styles.suggestions}>
              {suggestions.map((s) => (
                <Pressable
                  key={s}
                  testID={`forge-ai-suggestion-${s.slice(0, 12)}`}
                  onPress={() => send(s)}
                  style={styles.suggestion}
                >
                  <Text style={styles.suggestionText}>{s}</Text>
                  <Icon name="arrow-top-right" size={16} color={C.orange} />
                </Pressable>
              ))}
            </View>
          </View>
        }
      />

      {sending ? (
        <View style={styles.typing} testID="forge-ai-typing">
          <ActivityIndicator color={C.orange} />
          <Text style={styles.typingText}>Forge AI is thinking…</Text>
        </View>
      ) : null}

      {error ? (
        <View style={styles.errorRow} testID="forge-ai-error">
          <Icon name="alert-circle-outline" size={18} color={C.red} />
          <Text style={styles.errorText}>{error}</Text>
          {lastFailed ? (
            <Pressable
              onPress={() => send(lastFailed)}
              style={styles.retryButton}
              testID="forge-ai-retry"
            >
              <Text style={styles.retryText}>Retry</Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}

      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        keyboardVerticalOffset={Platform.OS === "ios" ? 80 : 0}
      >
        <View style={styles.inputBar}>
          <TextInput
            value={input}
            onChangeText={setInput}
            placeholder="Ask your coach anything…"
            placeholderTextColor={C.muted}
            style={styles.input}
            multiline
            maxLength={4000}
            testID="forge-ai-input"
            editable={!sending}
          />
          <Pressable
            testID="forge-ai-send"
            onPress={() => send(input)}
            disabled={sending || !input.trim()}
            style={({ pressed }) => [
              styles.sendBtn,
              (sending || !input.trim()) && styles.sendBtnDisabled,
              pressed && { opacity: 0.75 },
            ]}
          >
            <Icon name="send" size={20} color={C.bg} />
          </Pressable>
        </View>
      </KeyboardAvoidingView>

      <Modal
        visible={historyOpen}
        animationType="slide"
        transparent
        onRequestClose={() => setHistoryOpen(false)}
      >
        <View style={styles.modalBackdrop}>
          <View style={styles.modalSheet} testID="forge-ai-history-sheet">
            <View style={styles.modalHead}>
              <Text style={styles.modalTitle}>Conversations</Text>
              <Pressable onPress={() => setHistoryOpen(false)} testID="forge-ai-history-close">
                <Icon name="close" size={22} />
              </Pressable>
            </View>
            {conversations.length === 0 ? (
              <View style={styles.historyEmpty}>
                <Icon name="chat-outline" size={32} color={C.muted} />
                <Text style={styles.emptyBody}>No conversations yet.</Text>
              </View>
            ) : (
              <FlatList
                data={conversations}
                keyExtractor={(c) => c.conversation_id}
                renderItem={({ item }) => (
                  <View style={styles.convoRow}>
                    <Pressable
                      style={styles.convoBody}
                      onPress={() => loadConversation(item.conversation_id)}
                      testID={`forge-ai-open-${item.conversation_id}`}
                    >
                      <Text style={styles.convoTitle} numberOfLines={1}>
                        {item.title}
                      </Text>
                      <Text style={styles.muted}>
                        {item.message_count} messages · {new Date(item.updated_at).toLocaleString()}
                      </Text>
                    </Pressable>
                    <Pressable
                      onPress={() => deleteConversation(item.conversation_id)}
                      style={styles.convoDelete}
                      testID={`forge-ai-delete-${item.conversation_id}`}
                    >
                      <Icon name="trash-can-outline" size={20} color={C.red} />
                    </Pressable>
                  </View>
                )}
              />
            )}
            <Pressable
              style={styles.newConvoButton}
              onPress={newConversation}
              testID="forge-ai-history-new"
            >
              <Icon name="plus" size={18} color={C.bg} />
              <Text style={styles.newConvoText}>Start new conversation</Text>
            </Pressable>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.bg, paddingBottom: 90 },
  header: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 16,
    paddingVertical: 14,
    borderBottomWidth: 1,
    borderBottomColor: C.border,
  },
  headerTitleWrap: { flex: 1, marginLeft: 10 },
  kicker: { color: C.orange, fontSize: 11, fontWeight: "800", letterSpacing: 1.6 },
  headerTitle: { color: C.text, fontSize: 18, fontWeight: "800", marginTop: 4 },
  iconButton: {
    width: 40,
    height: 40,
    borderRadius: 12,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
    alignItems: "center",
    justifyContent: "center",
  },
  tierRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 16,
    paddingVertical: 10,
  },
  tierBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
    backgroundColor: "#FF6B3520",
    borderWidth: 1,
    borderColor: "#FF6B3540",
  },
  tierText: { color: C.orange, fontWeight: "800", fontSize: 12, letterSpacing: 0.5 },
  tierMeta: { color: C.muted, fontSize: 12 },
  list: { flex: 1 },
  listEmpty: { flexGrow: 1, justifyContent: "center", paddingHorizontal: 20 },
  bubble: {
    padding: 14,
    borderRadius: 16,
    marginTop: 10,
    maxWidth: "88%",
    borderWidth: 1,
  },
  bubbleUser: {
    alignSelf: "flex-end",
    backgroundColor: C.orange,
    borderColor: C.orange,
  },
  bubbleAI: {
    alignSelf: "flex-start",
    backgroundColor: C.card,
    borderColor: C.border,
  },
  bubbleText: { color: C.text, fontSize: 15, lineHeight: 22 },
  aiTag: { flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 6 },
  aiTagText: { color: C.orange, fontSize: 11, fontWeight: "800", letterSpacing: 1.2 },
  emptyWrap: { alignItems: "center", paddingHorizontal: 6 },
  emptyIcon: {
    width: 72,
    height: 72,
    borderRadius: 22,
    backgroundColor: "#FF6B3520",
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 14,
  },
  emptyTitle: { color: C.text, fontSize: 22, fontWeight: "800" },
  emptyBody: {
    color: C.muted,
    fontSize: 14,
    lineHeight: 20,
    textAlign: "center",
    marginTop: 8,
    maxWidth: 320,
  },
  suggestions: { gap: 10, marginTop: 22, width: "100%" },
  suggestion: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: 14,
    minHeight: 52,
    borderRadius: 14,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
  },
  suggestionText: { color: C.text, fontSize: 14, fontWeight: "600", flex: 1, marginRight: 10 },
  typing: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 20,
    paddingVertical: 6,
  },
  typingText: { color: C.muted, fontSize: 13 },
  errorRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    marginHorizontal: 16,
    marginBottom: 6,
    padding: 12,
    backgroundColor: "#DA363320",
    borderColor: "#DA363340",
    borderWidth: 1,
    borderRadius: 12,
  },
  errorText: { color: "#FFB2AF", flex: 1, fontSize: 13, lineHeight: 18 },
  retryButton: {
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 10,
    backgroundColor: C.orange,
  },
  retryText: { color: C.bg, fontWeight: "800", fontSize: 12 },
  inputBar: {
    flexDirection: "row",
    alignItems: "flex-end",
    padding: 12,
    gap: 8,
    borderTopWidth: 1,
    borderTopColor: C.border,
    backgroundColor: C.bg,
  },
  input: {
    flex: 1,
    minHeight: 46,
    maxHeight: 140,
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
    borderRadius: 14,
    paddingHorizontal: 14,
    paddingVertical: Platform.OS === "ios" ? 12 : 8,
    color: C.text,
    fontSize: 15,
  },
  sendBtn: {
    width: 46,
    height: 46,
    borderRadius: 14,
    backgroundColor: C.orange,
    alignItems: "center",
    justifyContent: "center",
  },
  sendBtnDisabled: { backgroundColor: C.card2 },
  modalBackdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.55)",
    justifyContent: "flex-end",
  },
  modalSheet: {
    backgroundColor: C.bg,
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    paddingHorizontal: 18,
    paddingTop: 16,
    paddingBottom: 30,
    maxHeight: "82%",
  },
  modalHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 14,
  },
  modalTitle: { color: C.text, fontSize: 18, fontWeight: "800" },
  historyEmpty: { alignItems: "center", paddingVertical: 40, gap: 8 },
  convoRow: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: C.card,
    borderWidth: 1,
    borderColor: C.border,
    borderRadius: 14,
    marginBottom: 10,
  },
  convoBody: { flex: 1, padding: 14 },
  convoDelete: { padding: 14 },
  convoTitle: { color: C.text, fontWeight: "800", fontSize: 15 },
  muted: { color: C.muted, fontSize: 12, marginTop: 4 },
  newConvoButton: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    marginTop: 12,
    minHeight: 52,
    borderRadius: 14,
    backgroundColor: C.orange,
  },
  newConvoText: { color: C.bg, fontWeight: "800" },
});
