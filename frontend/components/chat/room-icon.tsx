import {
  Box,
  Hash,
  LifeBuoy,
  Lightbulb,
  Megaphone,
  MessageCircle,
  Music,
  Palette,
  Rocket,
  Scissors,
  Sparkles,
  Users,
  Video,
  type LucideIcon,
} from "lucide-react";

const ICONS: Record<string, LucideIcon> = {
  "message-circle": MessageCircle,
  scissors: Scissors,
  box: Box,
  sparkles: Sparkles,
  "life-buoy": LifeBuoy,
  lightbulb: Lightbulb,
  megaphone: Megaphone,
  video: Video,
  users: Users,
  palette: Palette,
  music: Music,
  rocket: Rocket,
  hash: Hash,
};

export function RoomIcon({ name, className }: { name: string; className?: string }) {
  const Icon = ICONS[name] ?? Hash;
  return <Icon className={className} />;
}
