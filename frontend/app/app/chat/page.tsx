import { redirect } from "next/navigation";

// O bate-papo agora fica dentro da Comunidade; links antigos (notificações, favoritos) são redirecionados.
export default async function ChatRedirect({ searchParams }: { searchParams: Promise<{ sala?: string }> }) {
  const { sala } = await searchParams;
  redirect(`/app/comunidade?aba=chat${sala ? `&sala=${encodeURIComponent(sala)}` : ""}`);
}
