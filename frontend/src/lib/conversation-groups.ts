import type { ConversationSummary } from "./types";

export type ConversationGroup = {
  label: string;
  items: ConversationSummary[];
};

function startOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

function olderLabel(date: Date): string {
  return date.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function groupConversations(
  conversations: ConversationSummary[],
  now: Date = new Date(),
): ConversationGroup[] {
  const today = startOfDay(now).getTime();
  const yesterday = startOfDay(
    new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1),
  ).getTime();
  const weekStart = startOfDay(
    new Date(
      now.getFullYear(),
      now.getMonth(),
      now.getDate() - ((now.getDay() + 6) % 7),
    ),
  ).getTime();

  const groups = new Map<string, ConversationSummary[]>();
  for (const conversation of conversations) {
    const at = new Date(conversation.updated_at);
    const day = startOfDay(at).getTime();
    const label =
      day >= today
        ? "Today"
        : day >= yesterday
          ? "Yesterday"
          : day >= weekStart
            ? "Earlier this week"
            : olderLabel(at);
    const items = groups.get(label);
    if (items) items.push(conversation);
    else groups.set(label, [conversation]);
  }

  return [...groups].map(([label, items]) => ({ label, items }));
}
