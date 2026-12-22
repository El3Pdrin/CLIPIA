"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { LogOut } from "lucide-react";
import { PreferencesForm } from "@/components/onboarding/preferences-form";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FieldError, Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useChangePassword, useLogout, useMe, useUpdateProfile } from "@/hooks/use-auth";
import { strongPassword } from "@/lib/validation";
import type { Me } from "@/lib/types";

const profileSchema = z.object({
  name: z.string().trim().min(2, "Mínimo 2 caracteres").max(120),
  avatar_url: z.union([z.literal(""), z.string().url("URL inválida").max(500)]),
  username: z
    .string()
    .trim()
    .toLowerCase()
    .regex(/^[a-z0-9_.]{3,30}$/, "3 a 30 caracteres: letras minúsculas, números, _ ou ."),
  bio: z.string().max(300, "Máximo 300 caracteres"),
  is_public: z.boolean(),
});

function ProfileForm({ me }: { me: Me }) {
  const update = useUpdateProfile();
  const { register, handleSubmit, formState } = useForm<z.infer<typeof profileSchema>>({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      name: me.profile?.name ?? "",
      avatar_url: me.profile?.avatar_url ?? "",
      username: me.profile?.username ?? "",
      bio: me.profile?.bio ?? "",
      is_public: me.profile?.is_public ?? true,
    },
  });
  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={handleSubmit((v) =>
        update.mutate(
          { name: v.name, avatar_url: v.avatar_url || null, username: v.username, bio: v.bio, is_public: v.is_public },
          { onSuccess: () => toast.success("Perfil atualizado.") },
        ),
      )}
    >
      <div className="flex flex-col gap-2">
        <Label htmlFor="email">E-mail</Label>
        <Input id="email" value={me.email} disabled />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="name">Nome</Label>
        <Input id="name" {...register("name")} />
        <FieldError message={formState.errors.name?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="avatar_url">URL do avatar (opcional)</Label>
        <Input id="avatar_url" placeholder="https://…" {...register("avatar_url")} />
        <FieldError message={formState.errors.avatar_url?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="username">Nome de usuário</Label>
        <div className="flex items-center rounded-xl border border-line bg-bg2 focus-within:ring-2 focus-within:ring-brand-light/50">
          <span className="pl-3 text-sm text-fg-muted">@</span>
          <Input id="username" className="border-0 bg-transparent focus-visible:ring-0" {...register("username")} />
        </div>
        <FieldError message={formState.errors.username?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="bio">Biografia</Label>
        <Textarea id="bio" rows={3} maxLength={300} placeholder="Conte um pouco sobre você e seus vídeos" {...register("bio")} />
        <FieldError message={formState.errors.bio?.message} />
      </div>
      <label className="flex items-start gap-3 rounded-xl border border-line p-3 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 accent-brand" {...register("is_public")} />
        <span>
          <span className="block font-medium">Perfil público</span>
          <span className="text-fg-muted">Desmarcado: outros usuários veem seu nome, mas não suas publicações no perfil. E-mail nunca é exibido.</span>
        </span>
      </label>
      {update.error && <ErrorAlert error={update.error} />}
      <Button type="submit" loading={update.isPending} className="self-start">
        Salvar perfil
      </Button>
    </form>
  );
}

const pwSchema = z
  .object({ current_password: z.string().min(1, "Informe a senha atual"), new_password: strongPassword, confirm: z.string() })
  .refine((v) => v.new_password === v.confirm, { message: "As senhas não coincidem", path: ["confirm"] });

function PasswordForm() {
  const change = useChangePassword();
  const { register, handleSubmit, formState, reset } = useForm<z.infer<typeof pwSchema>>({
    resolver: zodResolver(pwSchema),
    defaultValues: { current_password: "", new_password: "", confirm: "" },
  });
  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={handleSubmit((v) =>
        change.mutate(
          { current_password: v.current_password, new_password: v.new_password },
          {
            onSuccess: () => {
              toast.success("Senha alterada.");
              reset();
            },
          },
        ),
      )}
    >
      <div className="flex flex-col gap-2">
        <Label htmlFor="current_password">Senha atual</Label>
        <Input id="current_password" type="password" autoComplete="current-password" {...register("current_password")} />
        <FieldError message={formState.errors.current_password?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="new_password">Nova senha</Label>
        <Input id="new_password" type="password" autoComplete="new-password" {...register("new_password")} />
        <FieldError message={formState.errors.new_password?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="confirm">Confirmar nova senha</Label>
        <Input id="confirm" type="password" autoComplete="new-password" {...register("confirm")} />
        <FieldError message={formState.errors.confirm?.message} />
      </div>
      {change.error && <ErrorAlert error={change.error} />}
      <Button type="submit" loading={change.isPending} className="self-start">
        Alterar senha
      </Button>
    </form>
  );
}

export default function SettingsPage() {
  const { data: me } = useMe();
  const logout = useLogout();
  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Configurações" description="Gerencie seu perfil e sua segurança." />
      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Perfil</CardTitle>
          </CardHeader>
          <CardContent>{me ? <ProfileForm me={me} /> : <Skeleton className="h-48" />}</CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Preferências de criação</CardTitle>
            <CardDescription>O que você contou sobre seus objetivos. Atualize quando quiser.</CardDescription>
          </CardHeader>
          <CardContent>
            <PreferencesForm />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Alterar senha</CardTitle>
            <CardDescription>Mínimo de 8 caracteres, com letras e números.</CardDescription>
          </CardHeader>
          <CardContent>
            <PasswordForm />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Sessão</CardTitle>
          </CardHeader>
          <CardContent>
            <Button variant="outline" onClick={() => logout.mutate()} loading={logout.isPending}>
              <LogOut /> Sair da conta
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
