"use client";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/select";
import { useVoices } from "@/hooks/use-youtube";

const GENDER: Record<string, string> = { F: "feminina", M: "masculina" };

/** Voz da narração: lista do provedor configurado; sem catálogo (provedor de demonstração), descrição livre. */
export function VoiceSelect({ value, onChange, language, emptyLabel, placeholder, disabled, id }: {
  value: string; onChange: (v: string) => void; language: string; emptyLabel: string; placeholder?: string; disabled?: boolean; id?: string;
}) {
  const { data } = useVoices(language);
  const voices = data?.voices ?? [];
  if (!voices.length) {
    return <Input id={id} value={value} maxLength={80} disabled={disabled} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />;
  }
  const legacy = value && !voices.some((v) => v.id === value);
  return (
    <NativeSelect id={id} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
      <option value="">{emptyLabel}</option>
      {legacy && <option value={value}>{value} (descrição anterior)</option>}
      {voices.map((v) => <option key={v.id} value={v.id}>{v.name} ({GENDER[v.gender] ?? v.gender})</option>)}
    </NativeSelect>
  );
}
