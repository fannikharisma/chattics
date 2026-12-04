/** Provider values are the backend contract; labels are the prototype copy. */

export const PROVIDERS = [
  { value: "gemini", label: "Google Gemini" },
  { value: "openai", label: "OpenAI" },
  { value: "anthropic", label: "Anthropic Claude" },
  { value: "other", label: "Other (OpenAI-compatible address)" },
] as const;

export function providerLabel(value: string | null): string {
  if (!value) return "AI model";
  return (
    PROVIDERS.find((provider) => provider.value === value)?.label ?? value
  );
}