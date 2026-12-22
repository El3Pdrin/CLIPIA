import {
  Box, Briefcase, CalendarDays, Clapperboard, Compass, Film, Layers, Library, PlaySquare, Scissors, User, Users, UsersRound,
  type LucideIcon,
} from "lucide-react";
import type { ArtVariant } from "@/components/landing/art";

/** Valores aceitos pelo backend (schemas.OnboardingAnswers). */
export interface OnboardingAnswers {
  usage: string | null;
  goals: string[];
  tools: string[];
  source: string | null;
  source_other: string | null;
  difficulty: string | null;
}

export interface Onboarding {
  pending: boolean;
  step: number;
  answers: OnboardingAnswers;
  completed_at: string | null;
  terms_accepted_at: string | null;
}

export interface Choice {
  value: string;
  label: string;
  desc?: string;
  icon?: LucideIcon;
  art?: ArtVariant;
  href?: string;
}

export const USAGE: Choice[] = [
  { value: "pessoal", label: "Uso pessoal", desc: "Quero criar conteúdos, vídeos e projetos para minhas próprias necessidades.", icon: User },
  { value: "empresa", label: "Empresa ou equipe", desc: "Quero utilizar o CLIPIA para minha empresa, negócio ou equipe de criação.", icon: Briefcase },
];

export const GOALS: Choice[] = [
  { value: "videos", label: "Criar vídeos e produções cinematográficas", desc: "Quero transformar minhas ideias em vídeos utilizando inteligência artificial.", icon: Film },
  { value: "cortes", label: "Criar cortes para redes sociais", desc: "Quero transformar vídeos longos em cortes envolventes e conteúdos curtos.", icon: Scissors },
  { value: "youtube", label: "Produzir conteúdo para YouTube", desc: "Quero criar roteiros, narrações, imagens e materiais para meus canais.", icon: PlaySquare },
  { value: "personagens", label: "Criar personagens com inteligência artificial", desc: "Quero desenvolver personagens e utilizá-los em minhas produções.", icon: Users },
  { value: "empresa", label: "Criar conteúdo para minha empresa", desc: "Quero produzir vídeos e materiais para divulgar produtos, serviços e minha marca.", icon: Briefcase },
  { value: "explorar", label: "Explorar as possibilidades da inteligência artificial", desc: "Quero conhecer as ferramentas e descobrir o que consigo criar.", icon: Compass },
];

/** Somente ferramentas disponíveis hoje, com os nomes usados no menu. */
export const TOOLS: Choice[] = [
  { value: "clips", label: "AI Clips", desc: "Crie cortes inteligentes a partir de vídeos e conteúdos existentes.", icon: Clapperboard, art: "editor", href: "/app/clips" },
  { value: "stories", label: "AI Video 3D", desc: "Transforme suas ideias em produções audiovisuais com inteligência artificial.", icon: Box, art: "fantasy", href: "/app/stories" },
  { value: "youtube", label: "Estúdio YouTube", desc: "Produza roteiros, narrações, imagens e materiais para YouTube.", icon: PlaySquare, art: "podcast", href: "/app/youtube" },
  { value: "characters", label: "Personagens personalizados", desc: "Crie e utilize personagens nas suas produções.", icon: Users, art: "character", href: "/app/personagens" },
  { value: "community", label: "Comunidade", desc: "Explore conteúdos e compartilhe suas criações com outros usuários.", icon: UsersRound, art: "live", href: "/app/comunidade" },
  { value: "batch", label: "Produções em Lote", desc: "Produza vários vídeos para YouTube a partir de uma lista de ideias.", icon: Layers, art: "story", href: "/app/youtube/lote" },
  { value: "calendar", label: "Calendário", desc: "Acompanhe suas publicações agendadas em uma visão mensal.", icon: CalendarDays, art: "city", href: "/app/calendario" },
  { value: "library", label: "Biblioteca", desc: "Encontre vídeos, cortes, narrações e cenas prontos em um só lugar.", icon: Library, art: "creative", href: "/app/biblioteca" },
];

export const SOURCES: Choice[] = [
  { value: "instagram", label: "Instagram" },
  { value: "tiktok", label: "TikTok" },
  { value: "youtube", label: "YouTube" },
  { value: "google", label: "Google" },
  { value: "amigos", label: "Indicação de amigos" },
  { value: "influenciadores", label: "Influenciadores" },
  { value: "comunidades", label: "Comunidades online" },
  { value: "anuncios", label: "Anúncios" },
  { value: "outro", label: "Outro" },
];

export const DIFFICULTIES: Choice[] = [
  { value: "custos", label: "Custos elevados", desc: "Encontrar ferramentas de IA com preços acessíveis." },
  { value: "comecar", label: "Não sei por onde começar", desc: "Tenho dificuldade para transformar minhas ideias em produções." },
  { value: "qualidade", label: "Qualidade dos resultados", desc: "Nem sempre consigo alcançar o resultado visual que desejo." },
  { value: "edicao", label: "Edição e finalização", desc: "Tenho dificuldade para editar e finalizar meus conteúdos." },
  { value: "consistencia", label: "Consistência dos personagens", desc: "Quero manter a aparência e identidade dos personagens nas produções." },
  { value: "ferramentas", label: "Muitas ferramentas diferentes", desc: "Quero concentrar meu processo criativo em uma única plataforma." },
];

export const TOTAL_STEPS = 7;

/** Pode avançar? A etapa 4 é opcional; 6 e 7 têm validação própria. */
export function canContinue(step: number, a: OnboardingAnswers): boolean {
  if (step === 1) return !!a.usage;
  if (step === 2) return a.goals.length > 0;
  if (step === 3) return a.tools.length > 0;
  if (step === 5) return !!a.difficulty;
  return true;
}

export function toggle(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}
